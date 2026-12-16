"""Read-only subset of frozen PRE_WEEKEND validation (shadow d8eecc7).

Verify the parent against its own protocol. No initialization or official log writer.
"""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import zipfile

import numpy as np

from .data import load_races, sha256
from .model import Config

METHODS=('engine','recent_form','recent_mean_simulator')
SCALE=0.85956
SAMPLES=8192
CONFIG=dict(driver_prior_var=.20,team_prior_var=.40,grid_prior_var=.20,
            grid_prior_mean=.50,observation_var=.35,drift_var=.012,
            season_retention=.85,regime_retention=.35,temperature=.30,robust_clip=2.5)

def utc_now(): return datetime.now(timezone.utc)
def instant(value):
    if not isinstance(value,str): raise ValueError('Missing UTC timestamp')
    t=datetime.fromisoformat(value.replace('Z','+00:00'))
    if t.tzinfo is None: raise ValueError('Timestamp timezone required')
    return t.astimezone(timezone.utc)
def stamp(t): return t.astimezone(timezone.utc).isoformat().replace('+00:00','Z')
def digest(obj):
    return hashlib.sha256(json.dumps({k:v for k,v in obj.items() if k!='digest'},sort_keys=True,allow_nan=False).encode()).hexdigest()
def read_json(path): return json.loads(Path(path).read_text('utf-8-sig'))
def resolve(base,value):
    if not isinstance(value,str) or not value: raise ValueError('Missing local file path')
    p=Path(value)
    return p.resolve() if p.is_absolute() else (base/p).resolve()
def verified_record(path):
    obj=read_json(path)
    if obj.get('digest')!=digest(obj):raise ValueError('Log integrity failure: '+str(path))
    return obj

def protocol(log_dir):
    p=verified_record(Path(log_dir)/'protocol.json')
    if p.get('stage','PRE_WEEKEND') != 'PRE_WEEKEND':
        raise ValueError('Wrong stage for this log')
    if (p['kind']!='prospective_protocol' or p['season']!=2027 or p['methods']!=list(METHODS)
        or p['scale']!=SCALE or p['samples']!=SAMPLES or p['config']!=CONFIG or asdict(Config())!=CONFIG):
        raise ValueError('Frozen protocol changed')
    return p

def artifact(desc,base,cutoff,run_time,parse=True):
    """Bind reviewed availability to exact bytes/revision, not retrieval time."""
    if not isinstance(desc,dict):raise ValueError('Missing artifact descriptor')
    for key in ('path','sha256','revision','published_at_utc','source_url','availability'):
        if not desc.get(key):raise ValueError('Missing input '+key)
    published=instant(desc['published_at_utc'])
    if published>cutoff:raise ValueError('Input revision published after cutoff')
    if published>run_time:raise ValueError('Input revision published after actual run')
    review=desc['availability']
    if review.get('status')!='verified' or not review.get('reviewed_by'):
        raise ValueError('Availability not verified')
    if instant(review.get('reviewed_at_utc'))>run_time:raise ValueError('Availability review is in the future')
    evidence_path=resolve(base,review.get('evidence_path'))
    evidence_bytes=evidence_path.read_bytes()
    if hashlib.sha256(evidence_bytes).hexdigest()!=review.get('evidence_sha256'):raise ValueError('Availability evidence hash mismatch')
    evidence=json.loads(evidence_bytes.decode('utf-8-sig'))
    expected={'subject_sha256':desc['sha256'],'revision':desc['revision'],
              'published_at_utc':desc['published_at_utc'],'source_url':desc['source_url']}
    if any(evidence.get(k)!=v for k,v in expected.items()) or not evidence.get('publication_basis'):
        raise ValueError('Evidence does not bind this exact revision/publication')
    path=resolve(base,desc['path'])
    raw=path.read_bytes() if parse else None
    actual=hashlib.sha256(raw).hexdigest() if parse else sha256(path)
    if actual!=desc['sha256']:raise ValueError('Input content hash mismatch')
    record=dict(desc,resolved_path=str(path),evidence=evidence,evidence_resolved_path=str(evidence_path))
    return (json.loads(raw.decode('utf-8-sig')) if parse else path),record

def schedule_fields(obj):
    if set(obj)!={'event_id','year','name','fp1_start_utc','race_start_utc'}:
        raise ValueError('Schedule must contain only event identity and scheduled starts')
    if type(obj['event_id']) is not int or obj['event_id']<=0 or obj['year']!=2027:
        raise ValueError('Require a positive event ID and 2027 season')
    fp1=instant(obj['fp1_start_utc']);race=instant(obj['race_start_utc'])
    if fp1.year!=2027 or race.year!=2027 or not fp1<race:raise ValueError('Invalid 2027 schedule')
    return fp1-timedelta(hours=24),race

def history_from(desc,base,cutoff,now):
    archive,record=artifact(desc,base,cutoff,now,parse=False)
    db=resolve(base,desc.get('database_path'))
    if sha256(db)!=desc.get('database_sha256'):raise ValueError('Database hash mismatch')
    with zipfile.ZipFile(archive) as z:
        members=[i for i in z.infolist() if not i.is_dir() and i.filename.endswith(('.db','.sqlite'))]
        if len(members)!=1:raise ValueError('One SQLite member required')
        with z.open(members[0]) as f:expected=hashlib.file_digest(f,'sha256').hexdigest()
    if expected!=desc['database_sha256']:raise ValueError('Database is not the published archive revision')
    races=load_races(db)
    if sha256(db)!=expected or sha256(archive)!=desc['sha256']:raise ValueError('History changed during read')
    return races,dict(record,database_resolved_path=str(db))

def validate_forecast(f,p):
    if f['protocol_digest']!=p['digest'] or f['status']!='eligible':raise ValueError('Not an eligible frozen-protocol forecast')
    cutoff,race=schedule_fields(f['event'])
    if not instant(f['started_at_utc'])<=instant(f['completed_at_utc'])<=cutoff<race:
        raise ValueError('Late or invalid logged forecast')
    if f['cutoff_utc']!=stamp(cutoff) or f['seed']!=42+f['event']['event_id'] or f['samples']!=SAMPLES or f['scale']!=SCALE:
        raise ValueError('Forecast protocol parameters differ')
    if f['code']['commit']!=p['code']['commit'] or f['code']['sha256']!=p['code']['sha256']:
        raise ValueError('Forecast code identity differs')
    if set(f['methods'])!=set(METHODS):raise ValueError('Incomplete method set; exclude all methods')
    ids=[e['driver'] for e in f['roster']];n=len(ids)
    if n<3 or len(set(ids))!=n:raise ValueError('Invalid roster')
    for method in METHODS:
        rows=f['methods'][method]
        if [r['driver'] for r in rows]!=ids:raise ValueError('Methods do not share roster')
        probs=[r['win_probability'] for r in rows];ranks=[r['expected_finishing_rank'] for r in rows]
        if not all(np.isfinite(x) and 0<x<=1 for x in probs) or not np.isclose(sum(probs),1,atol=1e-8):raise ValueError('Invalid win probabilities')
        if not all(np.isfinite(x) and 1<=x<=n for x in ranks):raise ValueError('Invalid expected ranks')
