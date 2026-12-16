"""Local completed-race comparison. Never called by predict or backtest."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

import numpy as np

from .cli import baseline, score, validate_history
from .data import Entry, load_races, read_source, sha256
from .model import RatingModel, ranking_distribution

VERSION = 'v2026.23.0'
SAMPLES = 8192
TEAMS = {
    'McLaren': 'mclaren', 'Red Bull Racing': 'red-bull', 'Audi': 'audi',
    'Alpine': 'alpine', 'Cadillac': 'cadillac', 'Mercedes': 'mercedes',
    'Aston Martin': 'aston-martin', 'Ferrari': 'ferrari', 'Williams': 'williams',
    'Racing Bulls': 'racing-bulls', 'Haas F1 Team': 'haas',
}


def instant(value):
    if not isinstance(value, str):
        raise ValueError('Missing session time')
    t = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if t.tzinfo is None:
        raise ValueError('Missing timezone')
    return t.astimezone(timezone.utc)


def frozen_adjustment(entries, best):
    """Dot's fixed best-lap median/MAD adjustment, keyed by driver and team."""
    times = np.array([best[e] for e in entries if e in best], dtype=float)
    if len(times) < max(16, math.ceil(.75 * len(entries))):
        raise ValueError('Insufficient FP1 coverage')
    median = np.median(times)
    scale = 1.4826 * np.median(np.abs(times - median))
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError('Unusable FP1 spread')
    return np.array([.15 * np.clip((median - best[e]) / scale, -1.5, 1.5)
                     if e in best else 0. for e in entries])


def best_laps(laps, entries, start, end, limit):
    eligible = {(e.driver, e.team): e for e in entries}
    best = {}
    for lap in laps:
        entry = eligible.get((lap.get('driver'), lap.get('team')))
        if entry is None or lap.get('pit_out') is not False:
            continue
        fields = ('lap_duration', 'sector_1', 'sector_2', 'sector_3')
        if not all(type(lap.get(k)) in (float, int) and math.isfinite(lap[k])
                   and lap[k] > 0 for k in fields):
            continue
        try:
            when = instant(lap.get('start_utc'))
            duration = lap['lap_duration']
            finish = when + timedelta(seconds=duration)
        except (ValueError, OverflowError):
            continue
        if start <= when <= end and finish <= limit:
            best[entry] = min(duration, best.get(entry, duration))
    return best


def practice(db, race, entries, audit):
    sessions = {}
    for key, kind, start, end, name in db.execute("""
        SELECT session_key, kind, start_utc, end_utc, provider_name
        FROM sessions JOIN weekends USING (round)
        WHERE race_id=? AND round=? AND weekends.status='matched'
        AND sessions.status='matched'
        AND kind IN ('FREE_PRACTICE_1','QUALIFYING','SPRINT_QUALIFYING','SPRINT_RACE')
        """, (race.id, race.round)):
        if kind in sessions:
            raise ValueError('Ambiguous session')
        sessions[kind] = (key, instant(start), instant(end), name)
    if not {'FREE_PRACTICE_1', 'QUALIFYING'} <= sessions.keys():
        raise ValueError('Incomplete schedule')
    if ('SPRINT_RACE' in sessions) != ('SPRINT_QUALIFYING' in sessions):
        raise ValueError('Incomplete sprint schedule')
    key, start, end, name = sessions['FREE_PRACTICE_1']
    _, gp, _, gp_name = sessions['QUALIFYING']
    if name != 'Practice 1' or gp_name != 'Qualifying':
        raise ValueError('Session mismatch')
    first = gp
    if 'SPRINT_QUALIFYING' in sessions:
        _, first, _, sq_name = sessions['SPRINT_QUALIFYING']
        if first >= gp or sq_name != 'Sprint Qualifying':
            raise ValueError('Invalid sprint gate')
    cutoff = first - timedelta(hours=1)
    if not (start.year == race.year and start < end <= cutoff < gp
            and gp.date().isoformat() < race.date):
        raise ValueError('Practice outside cutoff')
    audit.update(cutoff=cutoff.strftime('%d %b %H:%M UTC'), sprint=first < gp)
    rows = db.execute("""
        SELECT d.driver_id, json_extract(d.payload, '$.team_name'), l.start_utc,
               l.lap_duration, l.sector_1, l.sector_2, l.sector_3,
               json_type(l.payload, '$.is_pit_out_lap')
        FROM laps l JOIN drivers d USING(session_key,driver_number)
        WHERE l.session_key=?""", (key,))
    laps = (dict(driver=driver, team=TEAMS.get(team), start_utc=t, lap_duration=duration,
                 sector_1=a, sector_2=b, sector_3=c, pit_out=flag != 'false')
            for driver, team, t, duration, a, b, c, flag in rows)
    best = best_laps(laps, entries, start, end, cutoff)
    audit['covered'] = len(best)
    return frozen_adjustment(entries, best)


def summarize(matrix, actual):
    metrics = score(matrix, actual)
    podium = matrix[:, :3].sum(1)
    metrics['podium_brier'] = float(np.mean((podium - (actual < 3))**2))
    return dict(metrics=metrics, win=matrix[:, 0].tolist(), podium=podium.tolist(),
                rank=(matrix @ np.arange(1, len(actual)+1)).tolist())


def replay(races, db):
    model = RatingModel()
    rows = []
    for race in validate_history(races):
        if race.year > 2026:
            break
        if not race.usable() or (model.last_date and race.date <= model.last_date):
            continue
        model.advance(race.year)
        if race.year == 2026:
            if not model.races:
                raise ValueError('Missing prior results')
            entries = tuple(sorted((Entry(e.driver, e.team) for e in race.entries),
                                   key=lambda e: e.driver))
            seed = 42 + race.id
            mean, cov = model.predict(entries, False)
            engine = ranking_distribution(mean, cov, seed, SAMPLES, model.cfg.temperature)
            recent = baseline(entries, model, 'recent', seed, SAMPLES, False)
            row = dict(id=race.id, date=race.date, through=model.last_date,
                       drivers=[e.driver for e in entries], covered=0, fallback=None)
            try:
                if db is None:
                    raise ValueError('No practice archive')
                offsets = practice(db, race, entries, row)
            except (ValueError, TypeError, OverflowError, sqlite3.Error) as error:
                row['fallback'] = str(error)
                candidate = recent
            else:
                form = np.array([model.recent.get(e.driver, 0.) for e in entries])
                candidate = ranking_distribution(form + offsets, np.zeros_like(cov), seed,
                                                 SAMPLES, model.cfg.temperature)
            # Only now join the classification, then train for later races.
            places = {(d, t): rank for d, t, rank, *_ in race.results}
            actual = np.array([places[e.driver, e.team] for e in entries])
            row.update(actual=actual.tolist(), engine=summarize(engine, actual-1),
                       recent=summarize(recent, actual-1), fp1=summarize(candidate, actual-1))
            rows.append(row)
        model.update(race)
    return rows


def history(root):
    # Reuse the pinned local cache read-only. Never repair a user's cache.
    cache = Path(os.getenv('F1_ENGINE_CACHE') or root/'F1_Prediction_Engine/cache')
    db = cache/'07ab1ff7725546e0dccb656f374ba4503ec27d66ed4d257d377866a240d993bc.sqlite'
    expected = '45f41354d72c24060daf6160c18c924e21a5cb074977778b26de25c53069b836'
    if db.is_file():
        if sha256(db) != expected:
            raise ValueError('Local F1DB cache failed verification')
        return load_races(db)
    with TemporaryDirectory() as temp:
        db, info = read_source(root, temp, VERSION)
        if info['database_sha256'] != expected:
            raise ValueError('Unexpected F1DB revision')
        return load_races(db)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', type=Path, required=True)
    parser.add_argument('--practice', type=Path)
    args = parser.parse_args()
    races = history(args.data_root)
    db = None
    if args.practice and args.practice.is_file():
        try:
            db = sqlite3.connect(args.practice.resolve().as_uri() + '?mode=ro', uri=True)
        except sqlite3.Error:
            pass
    try:
        rows = replay(races, db)
    finally:
        if db is not None:
            db.close()
    if [r['id'] for r in rows] != list(range(1150, 1173)):
        raise ValueError('Incomplete 2026 classifications')
    print(json.dumps(rows, allow_nan=False))


if __name__ == '__main__':
    main()
