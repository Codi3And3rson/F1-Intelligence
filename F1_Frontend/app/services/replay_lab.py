"""Read-only Replay Lab intake and deterministic scoring; no engine imports."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
from statistics import fmean
import uuid

STAGES = {
    'pre_grid': ('control', 'recent_form'),
    'post_grid': ('control', 'grid_only'),
}
NAMES = {'control': 'Existing engine', 'recent_form': 'Recent form', 'grid_only': 'Grid only'}
LABELS = {'pre_grid': 'Pre-grid', 'post_grid': 'Post-grid'}
TIE = 1e-14
MAX_BYTES = 32 * 1024 * 1024
TOKEN = re.compile(r'[a-z0-9][a-z0-9-]{0,99}\Z')
HEX = re.compile(r'[a-f0-9]{64}\Z')
EVENT_2026 = (
    'Australia', 'China', 'Japan', 'Miami', 'Canada', 'Monaco', 'Barcelona-Catalunya',
    'Austria', 'Great Britain', 'Belgium', 'Hungary', 'Netherlands', 'Italy', 'Spain',
    'Azerbaijan', 'Bahrain', 'Singapore', 'United States', 'Mexico', 'São Paulo',
    'Las Vegas', 'Qatar', 'Abu Dhabi',
)

def event_title(race_id):
    return EVENT_2026[race_id-1150] if 1150 <= race_id <= 1172 else f'Race {race_id}'

def entrant_name(driver):
    parts = driver.replace('-', ' ').split()
    return ' '.join('Jr.' if x == 'jr' else x.title() for x in parts)

def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def require(condition, reason):
    if not condition:
        raise ValueError(reason)

def day(text):
    require(type(text) is str, 'Missing race or training date.')
    try:
        d = date.fromisoformat(text)
    except ValueError as e:
        raise ValueError('Invalid date; use YYYY-MM-DD.') from e
    require(d.isoformat() == text, 'Dates must use YYYY-MM-DD.')
    return d

def matrix(raw, n, stage, method):
    why = f'{LABELS[stage]} / {NAMES[method]}: probability rows do not match the shared lineup.'
    require(type(raw) is list and len(raw) == n, why)
    require(all(type(r) is list and len(r) == n for r in raw), why)
    require(all(type(p) in (int, float) and 0 <= p <= 1 for r in raw for p in r),
            f'{LABELS[stage]} / {NAMES[method]}: invalid probability.')
    require(all(abs(math.fsum(r)-1) < 1e-8 for r in raw) and
            all(abs(math.fsum(col)-1) < 1e-8 for col in zip(*raw)),
            f'{LABELS[stage]} / {NAMES[method]}: incomplete probability distribution.')
    return tuple(tuple(r) for r in raw)

@dataclass(frozen=True)
class Entry:
    driver: str
    constructor: str
    grid: int | None
    grid_status: str | None

@dataclass(frozen=True)
class Forecast:
    key: str
    grid: tuple[tuple[float, ...], ...]

@dataclass(frozen=True)
class Replay:
    race_id: int
    year: int
    event_date: str
    training_through: str
    training_races: int
    per_race_seed: int
    entries: tuple[Entry, ...]
    stages: tuple[tuple[str, tuple[Forecast, ...]], ...]

    def forecasts(self, stage):
        return dict(self.stages)[stage]

@dataclass(frozen=True)
class Archive:
    replays: tuple[Replay, ...]
    sha256: str
    source_version: str
    source_hash: str
    samples: int
    exclusions: tuple[tuple[str, str], ...]
    # Outcome vault is not bound to any widget until Reveal/Score.
    _outcomes: tuple[tuple[int, tuple[int, ...]], ...]
    _scores: tuple

    def reveal(self, replay, stage):
        require(replay in self.replays, 'The forecast does not belong to this archive.')
        truth = dict(self._outcomes)[replay.race_id]
        official_checks = dict(dict(self._scores)[replay.race_id])[stage]
        scores = tuple(score_method(f, truth) for f in replay.forecasts(stage))
        for got, (_, expected) in zip(scores, official_checks, strict=True):
            for key, actual in [('top_pick_correct',got.credit),('rank_mae',got.rank_mae),('winner_log_loss',got.log_loss)]:
                require(math.isclose(actual, dict(expected)[key], rel_tol=1e-9, abs_tol=1e-9),
                        'Saved scores do not match this lineup, forecast and result. Comparison withheld.')
        return truth, scores

@dataclass(frozen=True)
class Score:
    key: str
    credit: float
    log_loss: float
    rank_mae: float
    top_five_hit: int
    top_five_count: int
    shortlist_hit: int
    shortlist_count: int

def read_archive(path):
    with Path(path).open('rb') as f:
        raw = f.read(MAX_BYTES+1)
    require(0 < len(raw) <= MAX_BYTES, 'The archive is empty or over the 32 MB limit.')
    obj = json.loads(raw.decode('utf-8-sig'))
    require(type(obj) is dict and obj.get('kind') == 'stage_benchmark' and
            type(obj.get('schema_version')) is int and obj['schema_version'] == 1,
            'Choose a saved stage benchmark (schema v1), not a single forecast or live feed.')
    src = obj.get('source')
    require(type(src) is dict and type(src.get('version')) is str and 0 < len(src['version']) <= 40
            and type(src.get('database_sha256')) is str and HEX.fullmatch(src['database_sha256']),
            'The archive lacks data-source provenance.')
    require(type(obj.get('samples')) is int and obj['samples'] > 0, 'Simulation count is missing.')
    rr = obj.get('races')
    require(type(rr) is list and 0 < len(rr) <= 500, 'The archive contains no supported races or too many races.')
    replays, outcomes, scores, seen = [], [], [], set()
    for row in rr:
        require(type(row) is dict, 'Invalid race record.')
        rid = row.get('race_id')
        require(type(rid) is int and rid > 0 and rid not in seen, 'Duplicate or invalid race ID.')
        seen.add(rid)
        race_day, fit = day(row.get('date')), day(row.get('training_through'))
        require(fit < race_day and row.get('year') == race_day.year, 'Training history is not strictly earlier than the target race.')
        require(type(row.get('training_races')) is int and row['training_races'] > 0 and
                type(row.get('per_race_seed')) is int and row['per_race_seed'] >= 0,
                'Training count or forecast seed is missing.')
        entries = row.get('entries')
        require(type(entries) is list and 3 <= len(entries) <= 100, 'Shared entrant list is missing or invalid.')
        field = []
        for e in entries:
            require(type(e) is dict and all(type(e.get(k)) is str and TOKEN.fullmatch(e[k]) for k in ('driver','team')),
                    'Invalid entrant ID or constructor.')
            g, gs = e.get('grid'), e.get('grid_status')
            require((g is None or (type(g) is int and 1 <= g <= len(entries))) and
                    gs in (None, 'numbered', 'pit_lane'),
                    'The stored grid has an invalid position or status.')
            field.append(Entry(e['driver'], e['team'], g, gs))
        require(len({e.driver for e in field}) == len(field), 'Duplicate driver in the shared lineup.')
        require(len({e.grid for e in field if e.grid is not None}) == sum(e.grid is not None for e in field),
                'Duplicate numbered grid position.')
        require(all(e.grid is not None or e.grid_status == 'pit_lane' for e in field),
                'Missing starting assignment; the post-grid comparison cannot be matched.')
        p, m = row.get('probabilities'), row.get('metrics')
        require(type(p) is dict and type(m) is dict, 'Forecast or saved score blocks are missing.')
        stage_rows, stage_scores = [], []
        for stage, methods in STAGES.items():
            require(type(p.get(stage)) is dict and type(m.get(stage)) is dict,
                    f'Missing {LABELS[stage]} comparison.')
            fm, ms = [], []
            for name in methods:
                block = m[stage].get(name)
                require(type(block) is dict and all(type(block.get(k)) in (int,float) and math.isfinite(block[k]) for k in
                        ('top_pick_correct','winner_log_loss','rank_mae')),
                        'Missing archived scores; this comparison cannot be reconciled.')
                fm.append(Forecast(name, matrix(p[stage].get(name),len(field),stage,name)))
                ms.append((name,tuple((k,block[k]) for k in ('top_pick_correct','winner_log_loss','rank_mae'))))
            stage_rows.append((stage,tuple(fm)))
            stage_scores.append((stage,tuple(ms)))
        result = row.get('actual_rank')
        require(type(result) is list and all(type(x) is int for x in result) and sorted(result) == list(range(1,len(field)+1)),
                'Actual finish order cannot be matched to the forecast lineup.')
        replays.append(Replay(rid, race_day.year, row['date'], row['training_through'],
                              row['training_races'], row['per_race_seed'], tuple(field), tuple(stage_rows)))
        outcomes.append((rid,tuple(result)))
        scores.append((rid,tuple(stage_scores)))
    raw_skips = obj.get('skipped',[])
    require(type(raw_skips) is list and len(raw_skips) <= 500, 'Invalid list of exclusions.')
    skips = []
    for x in raw_skips:
        require(type(x) is dict and type(x.get('reason')) is str, 'Invalid excluded race.')
        day(x.get('date'))
        skips.append((x['date'],x['reason'][:260]))
    return Archive(tuple(sorted(replays,key=lambda x:(x.event_date,x.race_id))),hashlib.sha256(raw).hexdigest(),
                   src['version'],src['database_sha256'],obj['samples'],tuple(skips),tuple(outcomes),tuple(scores))

def ordered_forecast(f):
    return sorted(range(len(f.grid)), key=lambda i:(-f.grid[i][0],i))

def contenders(f, top_n=None, target=None):
    order = ordered_forecast(f)
    n = min(top_n,len(order)) if top_n is not None else next(
        (j for j in range(1,len(order)+1) if math.fsum(f.grid[i][0] for i in order[:j]) + TIE >= target),
        len(order))
    cut = f.grid[order[n-1]][0]
    return tuple(i for i in order if f.grid[i][0] >= cut-TIE)

def expected_position(row):
    return math.fsum((i+1)*p for i,p in enumerate(row))

def score_method(f, actual):
    winner = actual.index(1)
    first = ordered_forecast(f)[0]
    favorites = tuple(i for i in range(len(actual)) if abs(f.grid[i][0]-f.grid[first][0]) <= TIE)
    fixed = contenders(f,top_n=5)
    shortlist = contenders(f,target=.95)
    p = f.grid[winner][0]
    require(p>0,'Winner had zero archived probability; score is undefined.')
    return Score(f.key,1/len(favorites) if winner in favorites else 0.0,-math.log(p),
                 fmean(abs(expected_position(row)-r) for row,r in zip(f.grid,actual,strict=True)),
                 int(winner in fixed),len(fixed),int(winner in shortlist),len(shortlist))

def stage_manifest(archive,replay,stage):
    require(stage in STAGES and replay in archive.replays, 'No comparison is selected.')
    entries = [{'driver':e.driver,'constructor':e.constructor} for e in replay.entries]
    if stage == 'post_grid':
        for e, record in zip(replay.entries,entries,strict=True):
            record.update(grid=e.grid,grid_status=e.grid_status)
    return dict(kind='f1_replay_forecast_lock_v1',validation='historical_replay_not_prospective',
                archive_sha256=archive.sha256,source_version=archive.source_version,source_database_sha256=archive.source_hash,
                race_id=replay.race_id,event_date=replay.event_date,stage=stage,entries=entries,
                training_through=replay.training_through,training_races=replay.training_races,
                samples=archive.samples,seed=replay.per_race_seed,
                methods=[{'method':f.key,'matrix_sha256':digest(f.grid)} for f in replay.forecasts(stage)])

def save_lock(folder, payload):
    folder = Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    dest = folder/(uuid.uuid4().hex+'.json')
    record = dict(payload,locked_at_utc=datetime.now(timezone.utc).isoformat())
    encoded = (json.dumps(record,indent=2,allow_nan=False)+'\n').encode()
    with dest.open('xb') as f:
        f.write(encoded)
        f.flush()
        os.fsync(f.fileno())
    return dest

def verify_lock(path,payload):
    with Path(path).open('rb') as f:
        raw=f.read(100001)
    require(len(raw)<=100000,'Forecast lock could not be verified.')
    record=json.loads(raw)
    require(type(record) is dict and type(record.pop('locked_at_utc',None)) is str and
            record==payload,'Forecast lock no longer matches this review. Results remain hidden.')


def season_review(archive,year,stage):
    replays = [x for x in archive.replays if x.year == year]
    require(bool(replays), 'This season has no replay rows.')
    metrics = [archive.reveal(x,stage)[1] for x in replays]
    result = []
    for i,method in enumerate(STAGES[stage]):
        scores = [grid[i] for grid in metrics]
        n = len(scores)
        result.append(dict(method=method,races=n,picks=sum(s.credit for s in scores),
                           log_loss=fmean(s.log_loss for s in scores),rank_mae=fmean(s.rank_mae for s in scores),
                           top_five=sum(s.top_five_hit for s in scores),top_five_size=fmean(s.top_five_count for s in scores),
                           shortlist95=sum(s.shortlist_hit for s in scores),shortlist95_size=fmean(s.shortlist_count for s in scores)))
    return result,tuple(zip(replays,metrics,strict=True))


def season_rows(archive,year,stage):
    return season_review(archive,year,stage)[0]
