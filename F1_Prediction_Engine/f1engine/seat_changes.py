"""Dated seat notices. The cutoff query never reads classification or practice data."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re


def notices():
    return json.loads(Path(__file__).with_name('seat_changes.json').read_text(encoding='utf-8-sig'))


def available(stamp, cutoff):
    # The source displays minutes. Wait until the whole stated minute has elapsed.
    if not isinstance(stamp, str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d)?Z', stamp):
        return False
    try:
        when = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
        return when + timedelta(seconds=60 if len(stamp)==17 else 1) <= cutoff
    except (ValueError, OverflowError):
        return False


def as_of(race_id, cutoff, *, records=None):
    """Return only eligible announcement revisions, never a roster or a participation flag."""
    if cutoff.utcoffset() is None:
        raise ValueError('An offset-aware cutoff is required')
    cutoff = cutoff.astimezone(timezone.utc)
    candidates = notices() if records is None else records
    visible = {}
    fields = ('id','race_id','round','event','constructor_id','incoming_driver_id','outgoing_driver_id',
              'scope','role','source_url','published','supersedes','revision_published','verified')
    for row in candidates:
        if row['race_id'] != race_id or row['scope'] == 'Season only':
            continue
        if row.get('verified') is not True or not row.get('source_url') or not available(row.get('published'), cutoff):
            continue
        if row.get('supersedes') or 'revision_published' in row:
            if not available(row.get('revision_published'), cutoff):
                continue
        if row['id'] in visible:
            raise ValueError('Duplicate announcement revision')
        visible[row['id']] = {k:row[k] for k in fields if k in row}
    replaced = {row['supersedes'] for row in visible.values() if row.get('supersedes')}
    return [r for key,r in visible.items() if key not in replaced]


def attach_timeline(con, cards):
    """Enrich only the historical export, using exact event, constructor and driver keys."""
    by_id = {card['driver_id']:card for card in cards}
    sessions = set(con.execute("""SELECT race_id,constructor_id,driver_id FROM race_data
                                  WHERE type='FREE_PRACTICE_1_RESULT'"""))
    for card in cards:
        card['announced_substitutions'] = []
    for notice in notices():
        rid, team, driver = notice['race_id'], notice['constructor_id'], notice['incoming_driver_id']
        if con.execute('SELECT round FROM race WHERE year=2026 AND id=?',(rid,)).fetchone() != (notice['round'],):
            raise ValueError('Unknown event or round')
        if notice['scope']=='FP1':
            actual = dict(session='FP1', appeared=True if (rid,team,driver) in sessions else None)
        else:
            entry = next((r for r in by_id[driver]['events'] if r['race_id']==rid and r['constructor_id']==team),None)
            actual = dict(session='Race', started=entry['started'] if entry else None,
                          status=entry['status'] if entry else None)
        record = dict(notice, actual=actual)
        if notice['id']=='1170-haas-fp1':
            record['recap'] = dict(published='2026-11-20',
                source_url='https://www.haasf1team.com/news/las-vegas-grand-prix-practice-recap-1',
                fact='Haas reports one lap for Hirakawa. No FP1 times were recorded.')
        for key in (driver, notice['outgoing_driver_id']):
            if key in by_id:
                by_id[key]['announced_substitutions'].append(record)
