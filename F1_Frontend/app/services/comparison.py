"""Read-only, post-forecast comparison with F1DB classification display order."""
from contextlib import closing
from hashlib import file_digest
import os
from pathlib import Path
import re
import sqlite3


def cached_history(report, engine_root):
    """Reopen an existing cache without invoking the engine or extracting data."""
    source = report.get('source', {})
    archive = source.get('sha256')
    if not isinstance(archive, str) or not re.fullmatch('[a-f0-9]{64}', archive):
        raise ValueError('No verified cache reference. Load local history to compare.')
    db = Path(os.getenv('F1_ENGINE_CACHE', Path(engine_root).resolve() / 'cache')) / (archive + '.sqlite')
    if not db.is_file():
        raise ValueError('No cached classification for this release. Load local history to compare.')
    with db.open('rb') as stream:
        digest = file_digest(stream, 'sha256').hexdigest()
    if digest != source.get('database_sha256'):
        raise ValueError('Local database SHA-256 differs from the saved forecast source.')
    with closing(sqlite3.connect(db.as_uri() + '?mode=ro&immutable=1', uri=True)) as con:
        races = con.execute('SELECT id,year,round,date,circuit_id,circuit_layout_id FROM race').fetchall()
        race, _ = resolve_event(report, races)
        results = con.execute(
            'SELECT race_id,driver_id,constructor_id,position_display_order,position_text '
            "FROM race_data WHERE type='RACE_RESULT' AND race_id=?", (race[0],)).fetchall()
    return dict(races=races, results=results, source={'database_sha256': digest})


def resolve_event(report, races):
    request = report.get('request', {})
    when = request.get('date')
    if not isinstance(when, str) or not when:
        raise ValueError('The saved forecast has no event date.')
    ids = [obj[key] for obj in (report, request) for key in ('event_id', 'race_id') if key in obj]
    if ids:
        if any(type(i) is not int or i <= 0 or i != ids[0] for i in ids):
            raise ValueError('Invalid or conflicting event IDs in the saved forecast.')
        matches = [r for r in races if r[0] == ids[0]]
        if len(matches) != 1:
            raise ValueError(f'Expected one local event with ID {ids[0]}. Found {len(matches)}.')
        if matches[0][3] != when:
            raise ValueError(f'Event {ids[0]} is dated {matches[0][3]} locally. The forecast is dated {when}.')
        return matches[0], False
    matches = [r for r in races if r[3] == when]
    if len(matches) != 1:
        raise ValueError(f'No saved event ID. Found {len(matches)} local events on {when}. A unique event is required.')
    return matches[0], True


def compare(report, history):
    race, inferred = resolve_event(report, history['races'])
    expected = report.get('source', {}).get('database_sha256')
    actual = history.get('source', {}).get('database_sha256')
    if inferred and not expected:
        raise ValueError('No saved event ID or database hash. Cannot verify the event by date.')
    if expected and expected != actual:
        raise ValueError('Local classification source does not match the saved database SHA-256.')
    results = [r for r in history['results'] if r[0] == race[0]]
    if not results:
        raise ValueError(f'No local race results for event {race[0]} on {race[3]}.')
    by_driver = {}
    for row in results:
        if row[1] in by_driver:
            raise ValueError(f'Duplicate local result for {row[1]} in event {race[0]}.')
        by_driver[row[1]] = row
    forecast = {r['driver']: r for r in report['results']}
    if len(forecast) != len(report['results']):
        raise ValueError('Duplicate driver ID in the saved forecast.')
    entries = report['request'].get('entries')
    if not isinstance(entries, list) or any(not isinstance(e, dict) or
            not isinstance(e.get('driver'), str) for e in entries):
        raise ValueError('Missing or invalid saved request roster.')
    requested = {e['driver']: e.get('team') for e in entries}
    if len(requested) != len(entries) or requested != {d: r['team'] for d, r in forecast.items()}:
        raise ValueError('Driver or constructor IDs in the saved request differ from the forecast output.')
    issues = []
    for title, drivers in [('Forecast only', forecast.keys() - by_driver.keys()),
                           ('Classification only', by_driver.keys() - forecast.keys())]:
        if drivers:
            issues.append(title + ' — ' + ', '.join(sorted(drivers)))
    for driver in sorted(forecast.keys() & by_driver.keys()):
        if requested[driver] != by_driver[driver][2]:
            issues.append(f"{driver} — forecast team {requested[driver]}, local team {by_driver[driver][2]}")
    if issues:
        raise ValueError(f'Roster mismatch for event {race[0]}. ' + ' · '.join(issues))
    if any(type(r[3]) is not int for r in results) or {r[3] for r in results} != set(range(1, len(results)+1)):
        raise ValueError('Local classification order is incomplete or duplicated.')
    rows = []
    for driver, prediction in sorted(forecast.items(), key=lambda item: item[1]['expected_position']):
        _, _, _, order, status = by_driver[driver]
        position = prediction['expected_position']
        rows.append((driver, prediction['win']*100, prediction['podium']*100,
                     position, status or 'Unknown', order, abs(order-position)))
    return race, inferred, rows
