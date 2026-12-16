"""Opt-in local 2027 forecasts. Only eligible PRE_WEEKEND entries can be used."""
import argparse
from datetime import timedelta
import json
import math
from pathlib import Path

import numpy as np

from . import stage_gate as core
from .cli import baseline
from .data import Entry, validate_request, sha256
from .fp1_replay import (best_laps, distribution, frozen_adjustment,
                         qualifying_signal, GRID_WEIGHT, PACE_WEIGHT)
from .model import RatingModel


def deadlines(event):
    common = {"event_id", "year", "name", "fp1_start_utc", "race_start_utc"}
    if set(event) != common | {"sprint", "qualifying_start_utc", "sprint_qualifying_start_utc"}:
        raise ValueError("Require explicit format and scheduled starts only")
    history, race = core.schedule_fields({key: event[key] for key in common})
    gp = core.instant(event["qualifying_start_utc"])
    sprint = event["sprint"]
    sq = event["sprint_qualifying_start_utc"]
    if type(sprint) is not bool or sprint != (sq is not None):
        raise ValueError("Ambiguous Sprint Qualifying schedule")
    first = core.instant(sq) if sprint else gp
    if not core.instant(event["fp1_start_utc"]) < first <= gp < race or (sprint and first == gp):
        raise ValueError("Invalid qualifying order")
    return history, first - timedelta(minutes=60), race, "Sprint Qualifying" if sprint else "Qualifying"


def check_review(source, limit):
    evidence = source["evidence"]
    for value in (source["source_url"], source["revision"], source["availability"]["reviewed_by"],
                  evidence["publication_basis"], evidence.get("permission_basis")):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Require publication review and permission for benchmark use")
    review = core.instant(source["availability"]["reviewed_at_utc"])
    if not core.instant(source["published_at_utc"]) <= review <= limit:
        raise ValueError("Review predates publication or missed the source deadline")


def load_parent(log, event_id, now):
    # This is a different checkout. Validate the original code against its own
    # frozen protocol, as in score_log, then independently reproduce recent form.
    protocol = core.protocol(log)
    candidates = []
    for path in (Path(log) / 'forecasts').glob('*.json'):
        run = core.verified_record(path)
        if run['status'] == 'eligible' and run['event']['event_id'] == event_id:
            core.validate_forecast(run, protocol)
            candidates.append(run)
    if not candidates:
        raise ValueError('No eligible pre-weekend entry record')
    run = min(candidates, key=lambda r: (core.instant(r['completed_at_utc']), r['run_id']))
    if core.instant(run['completed_at_utc']) > now:
        raise ValueError('Future parent record')
    event = run['event']
    cutoff, race = core.schedule_fields(event)
    started = core.instant(run['started_at_utc'])
    if started < core.instant(protocol['created_utc']):
        raise ValueError('Run predates protocol')

    def source(role):
        saved = run['inputs'][role]
        review = dict(saved['availability'], evidence_path=saved['evidence_resolved_path'])
        return dict(saved, path=saved['resolved_path'], availability=review)

    schedule, _ = core.artifact(source('schedule'), Path.cwd(), cutoff, started)
    roster, _ = core.artifact(source('roster'), Path.cwd(), cutoff, started)
    if (schedule != event or set(roster) != {'event_id', 'complete', 'entries'}
            or roster['complete'] is not True or roster['event_id'] != event_id
            or any(set(row) != {'driver', 'team'} for row in roster['entries'])
            or sorted(roster['entries'], key=lambda r: r['driver']) != run['roster']):
        raise ValueError('Original entry or schedule verification failed')
    _, entries = validate_request(dict(stage='roster', date=race.date().isoformat(),
                                       entries=run['roster']))
    history = source('history')
    history['database_path'] = history['database_resolved_path']
    races, _ = core.history_from(history, Path.cwd(), cutoff, started)
    model = RatingModel()
    used = []
    for r in races:
        if r.id == event_id or r.date >= cutoff.date().isoformat():
            continue
        if r.usable() and (not model.last_date or r.date > model.last_date):
            model.update(r)
            used.append(r.id)
    if not used or used != run['training_race_ids'] or model.last_date != run['training_through']:
        raise ValueError('Training history differs')
    model.advance(2027)
    base = baseline(entries, model, 'recent', run['seed'], core.SAMPLES, False)
    for i, row in enumerate(run['methods']['recent_form']):
        if (row['team'] != entries[i].team or row['win_probability'] != base[i, 0]
                or not math.isclose(row['expected_finishing_rank'],
                                    base[i] @ np.arange(1, len(entries)+1), abs_tol=1e-12)):
            raise ValueError('Recent form differs from original forecast')
    return run, entries, model, base


def reviewed(path, limit, now):
    path = Path(path).resolve()
    desc = core.read_json(path)
    data, record = core.artifact(desc, path.parent, limit, now)
    # Ensure malformed evidence cannot make even a fallback unserializable.
    json.dumps(record, allow_nan=False)
    check_review(record, min(limit, now))
    received = core.instant(desc['received_at_utc'])
    published = core.instant(desc['published_at_utc'])
    if not published <= received <= core.instant(record['availability']['reviewed_at_utc']):
        raise ValueError('Invalid or late receipt')
    return data, record


def schedule_for(run, schedule_path, now, audit):
    if not schedule_path:
        raise ValueError('Missing FP1 schedule or data')
    schedule, source = reviewed(schedule_path, now, now)
    event = run['event']
    if any(schedule.get(k) != v for k, v in event.items()):
        raise ValueError('Schedule mismatch')
    session = schedule.pop('fp1_session_key')
    end = core.instant(schedule.pop('fp1_end_utc'))
    start = core.instant(event['fp1_start_utc'])
    _, cutoff, _, first = deadlines(schedule)
    if type(session) is not int or session <= 0:
        raise ValueError('Invalid FP1 session key')
    audit.update(cutoff_utc=core.stamp(cutoff), first_qualifying=first,
                 schedule_sha256=source['sha256'], fp1_session_key=session)
    if not start < end <= cutoff or end > now:
        raise ValueError('Outside practice window')
    audit['schedule'] = source
    return schedule, session, start, end, cutoff


def practice(event, entries, session, start, end, cutoff, practice_path, now, audit):
    if not practice_path:
        raise ValueError('Missing practice data')
    # Later stages must still use only the original pre-qualifying information.
    now = min(now, cutoff - timedelta(microseconds=1))
    check_review(audit['schedule'], now)
    if not start < end <= now < cutoff:
        raise ValueError('Outside post-FP1 shadow window')
    packet, data = reviewed(practice_path, cutoff, now)
    published = core.instant(data['published_at_utc'])
    if (set(packet) != {'event_id', 'session_key', 'kind', 'laps'}
            or packet['kind'] != 'FREE_PRACTICE_1' or packet['session_key'] != session
            or packet['event_id'] != event['event_id'] or not isinstance(packet['laps'], list)
            or published < end):
        raise ValueError('Wrong or incomplete FP1 snapshot')
    fields = {'driver', 'team', 'start_utc', 'lap_duration', 'sector_1',
              'sector_2', 'sector_3', 'pit_out'}
    if any(not isinstance(row, dict) or not set(row) <= fields for row in packet['laps']):
        raise ValueError('Unexpected fields in FP1 laps')
    best = best_laps(packet['laps'], entries, start, end, min(cutoff, published))
    audit.update(covered=len(best), fp1=data)
    return frozen_adjustment(entries, best)


def stage_input(path, kind, entries, event, gp_start, now, audit):
    packet, source = reviewed(path, now, now)
    if (set(packet) != {'event_id', 'kind', 'entries'} or packet['kind'] != kind
            or packet['event_id'] != event['event_id']
            or not gp_start < core.instant(source['published_at_utc']) <= now):
        raise ValueError('Wrong event, session or publication window')
    rows = packet['entries']
    if not isinstance(rows, list) or len(rows) != len(entries):
        raise ValueError('Incomplete field')
    field = {(r['driver'], r['team']): r for r in rows}
    if set(field) != {(e.driver, e.team) for e in entries}:
        raise ValueError('Stage entries do not match verified field')
    audit['stage_source'] = source
    if kind == 'FINAL_GRID':
        if any(set(r) - {'driver', 'team', 'grid', 'grid_status'} for r in rows):
            raise ValueError('Unexpected grid fields')
        ordered = [field[e.driver, e.team] for e in entries]
        _, grid = validate_request(dict(date=core.instant(event['race_start_utc']).date().isoformat(),
                                        stage='grid', entries=ordered))
        return dict(grid=grid)
    fields = ('position', 'q1_ms', 'q2_ms', 'q3_ms')
    if any(set(r) != {'driver', 'team', *fields} for r in rows):
        raise ValueError('Unexpected qualifying fields')
    times = {k: tuple(r[f] for f in fields) for k, r in field.items()}
    positions = [v[0] for v in times.values() if v[0] is not None]
    if len(set(positions)) != len(positions):
        raise ValueError('Duplicate qualifying position')
    signal, audit['timed'] = qualifying_signal(entries, times)
    return dict(qualifying=signal)


def forecast(log, manifest, mode, *, clock=core.utc_now):
    """Read trusted local descriptors and return a separate, unsaved forecast."""
    if mode not in ('fp1', 'pace', 'final_grid'):
        raise ValueError('Choose a forecast stage')
    now = clock()
    manifest = Path(manifest).resolve()
    spec = core.read_json(manifest)
    if set(spec) - {'event_id', 'schedule', 'fp1', 'pace', 'final_grid'}:
        raise ValueError('Unexpected manifest fields')
    event_id = spec['event_id']
    if type(event_id) is not int or event_id <= 0:
        raise ValueError('Invalid event ID')
    run, entries, model, base = load_parent(log, event_id, now)
    event = run['event']
    audit = dict(mode=mode, event=event, parent_digest=run['digest'], seed=run['seed'],
                 training_through=model.last_date, samples=core.SAMPLES,
                 started_at_utc=core.stamp(now), manifest_sha256=sha256(manifest),
                 weights=dict(grid=GRID_WEIGHT, pace=PACE_WEIGHT))

    def path(key):
        return core.resolve(manifest.parent, spec.get(key))

    schedule, session, start, end, cutoff = schedule_for(run, path('schedule'), now, audit)
    race = core.instant(event['race_start_utc'])
    gp = core.instant(schedule['qualifying_start_utc'])
    if now >= race:
        raise ValueError('Race already started')
    extra = {}
    if mode != 'fp1':
        kind = 'QUALIFYING_RESULT' if mode == 'pace' else 'FINAL_GRID'
        extra = stage_input(path(mode), kind, entries, event, gp, now, audit)
    try:
        if mode == 'fp1' and now >= cutoff:
            raise ValueError('Late FP1 forecast')
        offsets = practice(event, entries, session, start, end, cutoff, path('fp1'), now, audit)
        audit['practice'] = 'applied'
    except (ValueError, OSError, KeyError, TypeError, AttributeError, OverflowError,
            RecursionError) as exc:
        audit.update(practice='fallback', reason=str(exc))
        offsets = np.zeros(len(entries))
    matrix = distribution(model, entries, offsets, run['seed'], **extra)
    finished = clock()
    if finished < now or finished >= race:
        raise ValueError('Invalid completion time')
    if mode == 'fp1' and finished >= cutoff:
        audit.update(practice='fallback', reason='Missed FP1 cutoff')
    if mode == 'fp1' and audit['practice'] == 'fallback':
        matrix = base
    audit.update(completed_at_utc=core.stamp(finished), results=[
        dict(driver=e.driver, team=e.team, win=float(row[0]), podium=float(row[:3].sum()),
             expected_position=float(row @ np.arange(1, len(entries)+1)),
             position_probabilities=row.tolist()) for e, row in zip(entries, matrix)])
    audit['digest'] = core.digest(audit)
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--log', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--mode', choices=['fp1', 'pace', 'final_grid'], required=True)
    args = parser.parse_args()
    print(json.dumps(forecast(args.log, args.manifest, args.mode), allow_nan=False))


if __name__ == '__main__':
    main()
