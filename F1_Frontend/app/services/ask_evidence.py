"""Read-only adapters for the calendar, reviewed intake and pre-weekend log."""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import re


class Unavailable(Exception):
    pass


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def verified(path, digest):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise Unavailable('Local evidence failed its integrity check.')
    return raw.decode('utf-8-sig')


def instant(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError('Timezone missing')
    return dt.astimezone(timezone.utc)


def opener(root, year):
    matches = []
    for row in read(root / 'MANIFESTS/F1-SRC-005.json'):
        if row['status'] != 'VERIFIED' or not Path(row['local_path']).name.startswith(f'{year}_calendar_venues_'):
            continue
        path = (root / row['local_path']).resolve()
        if not path.is_relative_to(root.resolve()):
            raise Unavailable('Invalid calendar path.')
        for race in json.loads(verified(path, row['sha256']))['races']:
            if race['round'] == 1 and date.fromisoformat(race['race_date']).year == year:
                matches.append(dict(year=year, name=race['event'], date=race['race_date']))
    if len(matches) != 1:
        raise Unavailable('Ambiguous season opener.' if matches else 'No verified season opener in the local calendar.')
    return matches[0]


def readiness(folder, event):
    matches = []
    for path in folder.glob('*remaining-input-verification*.json'):
        inputs = read(path)['inputs']
        identity = inputs['event_id']
        mapping = identity['mapping']
        if (mapping['year'], mapping['round'], mapping['race_date']) == (event['year'], 1, event['date']):
            matches.append(inputs)
    if len(matches) > 1:
        raise Unavailable('Ambiguous event mapping in the local intake.')
    inputs = matches[0] if matches else {}
    missing = []
    event_id = None
    identity = inputs.get('event_id', {})
    if identity.get('verification_status') == 'VERIFIED':
        path = (folder / identity['local_path']).resolve()
        if not path.is_relative_to(folder.resolve()):
            raise Unavailable('Invalid event evidence path.')
        raw = verified(path, identity['sha256'])
        fields = dict(re.findall(r'^(\w+): ([^\r\n]+)', raw, re.M))
        event_id = identity['event_id']
        if (type(event_id) is not int or event_id <= 0 or fields['id'] != str(event_id)
                or fields['date'] != event['date'] or fields['round'] != '1'
                or fields['grandPrixId'] != identity['mapping']['grand_prix_id']):
            raise Unavailable('Conflicting event identity.')
    else:
        missing.append('event ID')
    for key, label in [('fp1_schedule', 'published FP1 schedule revision'), ('event_roster', 'event roster')]:
        if inputs.get(key, {}).get('verification_status') != 'VERIFIED':
            missing.append(label)
    return event_id, missing


def frozen(path):
    obj = read(path)
    digest = obj.pop('digest')
    if sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest() != digest:
        raise ValueError('Invalid log digest')
    return dict(obj, digest=digest)


def eligible(f, protocol, event):
    """Mirror the frozen pre-weekend checks without importing the benchmark runner."""
    e = f['event']
    race = instant(e['race_start_utc'])
    cutoff = instant(e['fp1_start_utc']) - timedelta(hours=24)
    start, end = instant(f['started_at_utc']), instant(f['completed_at_utc'])
    methods = {'engine', 'recent_form', 'recent_mean_simulator'}
    if (f['kind'] != 'prospective_forecast' or f['status'] != 'eligible' or f['exclusions']
            or f.get('stage', 'PRE_WEEKEND') != 'PRE_WEEKEND'
            or f['protocol_digest'] != protocol['digest']
            or (e['event_id'], e['year'], race.date().isoformat()) != (event['id'], event['year'], event['date'])
            or not instant(protocol['created_utc']) <= start <= end <= cutoff
            or not cutoff + timedelta(hours=24) < race
            or end > datetime.now(timezone.utc) or instant(f['cutoff_utc']) != cutoff
            or f['seed'] != 42 + event['id'] or f['samples'] != protocol['samples']
            or f['scale'] != protocol['scale'] or set(f['methods']) != methods
            or any(f['code'][k] != protocol['code'][k] for k in ('commit', 'sha256'))
            or date.fromisoformat(f['training_through']) >= cutoff.date()):
        return False
    for key in ('history', 'schedule', 'roster'):
        item = f['inputs'][key]
        if (not item['revision'] or item['availability']['status'] != 'verified'
                or instant(item['published_at_utc']) > start):
            return False
    roster = [(r['driver'], r['team']) for r in f['roster']]
    n = len(roster)
    if n < 3 or len({d for d, _ in roster}) != n or not all(isinstance(d, str) and d and t for d, t in roster):
        return False
    for rows in f['methods'].values():
        if [(r['driver'], r['team']) for r in rows] != roster:
            return False
        probs = [r['win_probability'] for r in rows]
        if not all(0 < p <= 1 for p in probs) or not math.isclose(sum(probs), 1, abs_tol=1e-8):
            return False
        if not all(1 <= r['expected_finishing_rank'] <= n for r in rows):
            return False
    return True


def saved(log, event):
    if event['id'] is None or not (log / 'protocol.json').exists():
        return None
    protocol = frozen(log / 'protocol.json')
    if (protocol['kind'] != 'prospective_protocol' or protocol['season'] != event['year']
            or set(protocol['methods']) != {'engine', 'recent_form', 'recent_mean_simulator'}
            or protocol.get('stage', 'PRE_WEEKEND') != 'PRE_WEEKEND'):
        return None
    candidates = []
    for path in (log / 'forecasts').glob('*.json'):
        try:
            record = frozen(path)
            if eligible(record, protocol, event):
                candidates.append(record)
        except (KeyError, ValueError, TypeError, AttributeError, OSError, OverflowError):
            continue
    return min(candidates, key=lambda f: (instant(f['completed_at_utc']), f['run_id']), default=None)
