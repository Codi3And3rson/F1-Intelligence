"""Read-only local references for Historical Explorer, never predictor inputs.

Coverage tables are acquisition inventories, not independently verified payload
coverage. Their zero counts and unknown (blank) counts are intentionally distinct.
"""
import csv
import hashlib
import io
import json
import re
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path


TYRES = 'DATA/06_TYRES/F1-SRC-043/2026_nominations_by_event.json'
TYRE_RECEIPT = 'MANIFESTS/F1-SRC-043.json'
COVERAGE = 'MANIFESTS/F1-001_session_coverage.csv'
AVAILABILITY = 'MANIFESTS/F1-001_predictive_data_coverage.csv'
SUMMARY = 'MANIFESTS/F1-001_session_coverage_summary.json'
COUNT_FIELDS = ('f1db_result_rows', 'jolpica_entry_rows',
                'jolpica_nondeleted_lap_rows', 'fia_files_indexed',
                'fia_files_saved_verified')
COVERAGE_COLUMNS = ('event_category', 'event_key', 'year', 'round', 'race_date',
                    'circuit_id', 'circuit_layout_id', 'session',
                    'acquisition_status', *COUNT_FIELDS)
AVAILABILITY_COLUMNS = ('future_use', 'current_evidence_state',
                        'locally_verified_basis', 'source_ids',
                        'outstanding_gap', 'cutoff_or_usage_caution')


def _read_source(root, relative, description, source_ids, diagnostics):
    provenance = {'status': 'missing', 'local_path': relative, 'sha256': None,
                  'source_ids': source_ids, 'attribution': description,
                  'license': 'Coverage does not establish permission; consult source receipts.',
                  'asof': None}
    try:
        raw = (root / relative).read_bytes()
    except OSError as error:
        diagnostics.append(f'{relative}: not available ({error}).')
        return None, provenance
    provenance.update(status='loaded', sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))
    return raw, provenance


def _csv_rows(raw, required):
    reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline=''),strict=True)
    if not reader.fieldnames or not set(required).issubset(reader.fieldnames):
        raise ValueError('Required inventory columns are missing')
    if len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise ValueError('Duplicate inventory columns')
    rows = []
    for row in reader:
        if None in row:
            raise ValueError('Inventory row has more fields than its header')
        rows.append({key: value if value not in ('', None) else None for key, value in row.items()})
    return rows


def _integer(value):
    if type(value) is int:
        return value
    if isinstance(value, str) and re.fullmatch(r'\d+', value):
        return int(value)
    raise ValueError('Expected an integer')


def _iso_date(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError('Expected YYYY-MM-DD')
    return value


def _race_index(races, diagnostics):
    index = {}
    for row in races:
        try:
            if len(row) != 6:
                raise ValueError('Expected six race fields')
            race_id, year, round_number, race_date, circuit, layout = row
            if any(type(v) is not int for v in (race_id, year, round_number)):
                raise ValueError('Race identity must use integer IDs/year/round')
            _iso_date(race_date)
            if not isinstance(circuit, str) or not circuit:
                raise ValueError('Missing circuit ID')
            key = str(race_id)
            if key in index:
                raise ValueError('Duplicate race ID')
            index[key] = tuple(row)
        except (TypeError, ValueError) as error:
            diagnostics.append(f'Invalid F1DB race identity: {error}.')
    return index


def _load_coverage(raw, index, events, diagnostics):
    rows = _csv_rows(raw, COVERAGE_COLUMNS)
    candidates = []
    for number, row in enumerate(rows, 2):
        if row['event_category'] != 'Grand Prix':
            continue
        try:
            key = str(_integer(row['event_key']))
            race = index.get(key)
            if race is None:
                raise ValueError('race ID is not in the selected F1DB release')
            identity = (_integer(row['year']), _integer(row['round']),
                        _iso_date(row['race_date']), row['circuit_id'], row['circuit_layout_id'])
            if identity != race[1:]:
                raise ValueError('race ID/year/round/date/circuit/layout do not agree')
            if not isinstance(row['session'], str) or not row['session'].strip():
                raise ValueError('session is missing')
            for field in COUNT_FIELDS:
                if row[field] is not None:
                    row[field] = _integer(row[field])
                    if row[field] < 0:
                        raise ValueError('negative coverage count')
            candidates.append((key, row))
        except (ValueError, TypeError) as error:
            diagnostics.append(f'{COVERAGE} row {number}: skipped ({error}).')
    occurrences = Counter((key, row['session']) for key, row in candidates)
    duplicate_keys = {identity for identity, count in occurrences.items() if count > 1}
    for key, session in sorted(duplicate_keys):
        diagnostics.append(f'{COVERAGE}: duplicate {session} rows for race {key}; all ambiguous copies skipped.')
    for key, row in candidates:
        if (key, row['session']) not in duplicate_keys:
            events[key]['sessions'].append(row)
            events[key]['coverage_status'] = 'available'


def _load_tyres(root, raw, provenance, index, events, diagnostics):
    receipts = json.loads((root / TYRE_RECEIPT).read_text(encoding='utf-8-sig'))
    if not isinstance(receipts, list):
        raise ValueError('Tyre receipt is not a record list')
    matching = [r for r in receipts if isinstance(r, dict)
                and r.get('source_id') == 'F1-SRC-043' and r.get('local_path') == TYRES]
    if len(matching) != 1:
        raise ValueError('A unique tyre-file receipt is required')
    receipt = matching[0]
    if (receipt.get('status') != 'VERIFIED' or type(receipt.get('bytes')) is not int
            or receipt['bytes'] != len(raw) or receipt.get('sha256') != provenance['sha256']):
        raise ValueError('Tyre file size/hash does not match its verified receipt')
    provenance.update(status='verified', license=receipt.get('license'),
                      version=receipt.get('version'), asof=receipt.get('retrieved_at_utc'),
                      receipt=TYRE_RECEIPT, attribution='Pirelli press centre; locally transcribed factual nominations',
                      upstream=receipt.get('upstream'), validation=receipt.get('validation'),
                      independent_verification=receipt.get('independent_verification'))
    payload = json.loads(raw.decode('utf-8-sig'))
    if not isinstance(payload, dict) or not isinstance(payload.get('nominations'), list):
        raise ValueError('Invalid tyre nomination document')
    provenance['scope'] = payload.get('scope')
    candidates = []
    for number, original in enumerate(payload['nominations'], 1):
        try:
            if not isinstance(original, dict):
                raise ValueError('nomination must be an object')
            row = dict(original)
            for field in ('event','published_local','publisher_timezone'):
                if row.get(field) is not None and not isinstance(row[field],str):
                    raise ValueError('invalid text field: '+field)
            key = str(_integer(row.get('event_key')))
            race = index.get(key)
            if race is None:
                raise ValueError('race ID is not in the selected F1DB release')
            if (_integer(row.get('season')), _integer(row.get('round')), row.get('circuit_id')) != (race[1], race[2], race[4]):
                raise ValueError('race ID/year/round/circuit do not agree')
            if row.get('race_date') is not None and _iso_date(row['race_date']) != race[3]:
                raise ValueError('nomination race date does not agree')
            for field in ('hard', 'medium', 'soft'):
                if not isinstance(row.get(field), str) or not re.fullmatch(r'C\d+', row[field]):
                    raise ValueError('missing or invalid compound nomination')
            if not isinstance(row.get('source_url'), str) or not row['source_url'].startswith('https://'):
                raise ValueError('missing HTTPS supplier source URL')
            published = row.get('published_at_utc')
            timing = 'unknown'
            if published is not None:
                if not isinstance(published, str):
                    raise ValueError('invalid publication timestamp')
                timestamp = datetime.fromisoformat(published)
                if timestamp.utcoffset() is None:
                    raise ValueError('publication timestamp requires a timezone')
                timing = ('recorded_before_race_date' if timestamp.astimezone(timezone.utc).date() < date.fromisoformat(race[3])
                          else 'not_before_race_date')
            row.update(race_date=race[3], race_date_in_source='race_date' in original,
                       source_id='F1-SRC-043', publication_timing=timing)
            candidates.append((key, row))
        except (TypeError, ValueError) as error:
            diagnostics.append(f'{TYRES} nomination {number}: skipped ({error}).')
    duplicates = {key for key, count in Counter(key for key, _ in candidates).items() if count > 1}
    for key in sorted(duplicates):
        diagnostics.append(f'{TYRES}: duplicate nominations for race {key}; all ambiguous copies skipped.')
    for key, row in candidates:
        if key not in duplicates:
            events[key]['tyre_nomination'] = row


def load_event_metadata(data_root, races):
    """Return optional historical references without reading payloads named by them.

    ``races`` uses the existing six-field history-worker rows. Coverage matches
    all six identities. Supplier nominations lack dates, so their source identity
    matches ID/year/round/circuit; a supplied optional race date must also agree.
    Publication timing is a date-level observation, never as-of certification.
    """
    root = Path(data_root)
    diagnostics = []
    index = _race_index(races, diagnostics)
    events = {key: {'tyre_nomination': None, 'sessions': [], 'coverage_status': 'not_indexed'}
              for key in index}
    coverage_raw, coverage_source = _read_source(root, COVERAGE, 'Local F1-001 session coverage inventory',
                                                ['F1-SRC-008', 'F1-SRC-009', 'F1-SRC-012', 'F1-SRC-001'], diagnostics)
    tyre_raw, tyre_source = _read_source(root, TYRES, 'Pirelli press centre; local factual reference',
                                       ['F1-SRC-043'], diagnostics)
    availability_raw, availability_source = _read_source(root, AVAILABILITY,
                                                        'Local F1-001 archive-wide predictive-data inventory', [], diagnostics)
    sources = {'coverage': coverage_source, 'tyres': tyre_source, 'availability': availability_source}
    try:
        summary = json.loads((root / SUMMARY).read_text(encoding='utf-8-sig'))
        if isinstance(summary, dict):
            coverage_source['asof'] = summary.get('verified_at_utc')
            availability_source['asof'] = summary.get('verified_at_utc')
            coverage_source['methodology'] = summary.get('methodology')
    except (OSError, ValueError):
        pass  # An optional audit timestamp is unknown when its summary is absent.
    if coverage_raw is not None:
        try:
            _load_coverage(coverage_raw, index, events, diagnostics)
        except (ValueError, UnicodeError, csv.Error) as error:
            coverage_source['status'] = 'invalid'
            diagnostics.append(f'{COVERAGE}: not loaded ({error}).')
    if coverage_source['status'] != 'loaded':
        for event in events.values():
            event['coverage_status'] = 'unavailable'
    if tyre_raw is not None:
        try:
            _load_tyres(root, tyre_raw, tyre_source, index, events, diagnostics)
        except (OSError, ValueError, UnicodeError) as error:
            tyre_source['status'] = 'invalid'
            diagnostics.append(f'{TYRES}: not loaded ({error}).')
    availability = []
    if availability_raw is not None:
        try:
            availability = _csv_rows(availability_raw, AVAILABILITY_COLUMNS)
            availability_source['source_ids'] = sorted({source for row in availability
                                                        for source in (row.get('source_ids') or '').split('|') if source})
            availability_source['scope'] = 'Archive-wide inventory; not coverage for the selected event.'
        except (ValueError, UnicodeError, csv.Error) as error:
            availability_source['status'] = 'invalid'
            diagnostics.append(f'{AVAILABILITY}: not loaded ({error}).')
    return {'events': events, 'sources': sources, 'availability': availability,
            'diagnostics': diagnostics,
            'scope': 'Retrospective reference display only. Inventories are not payload coverage, permission, or forecast-cutoff certification. Not used by the prediction engine.'}
