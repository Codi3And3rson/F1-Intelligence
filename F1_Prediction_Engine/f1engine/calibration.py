"""Development-only temperature selection and locked, sequential evaluation."""
from dataclasses import asdict,replace
import hashlib
import json
from pathlib import Path
import numpy as np
from .model import Config


def fingerprint(artifact):
    payload={k:v for k,v in artifact.items() if k!='artifact_digest'}
    return hashlib.sha256(json.dumps(payload,sort_keys=True,allow_nan=False).encode()).hexdigest()


def diagnostics(rows):
    """Equal-width reliability bins over entrant win probabilities; no fitting."""
    output={}
    for model in rows[0]['probabilities']:
        probabilities=[];outcomes=[]
        for row in rows:
            probabilities.extend(p[0] for p in row['probabilities'][model])
            outcomes.extend(int(rank==1) for rank in row['actual_rank'])
        p=np.asarray(probabilities);y=np.asarray(outcomes);bins=[];ece=0.
        for i in range(10):
            mask=(p>=i/10)&((p<(i+1)/10) if i<9 else (p<=1))
            count=int(mask.sum())
            predicted=float(p[mask].mean()) if count else None
            observed=float(y[mask].mean()) if count else None
            if count:ece+=count/len(p)*abs(predicted-observed)
            bins.append(dict(lower=i/10,upper=(i+1)/10,count=count,mean_probability=predicted,observed_frequency=observed))
        output[model]=dict(entrant_count=len(p),expected_calibration_error=ece,bins=bins)
    return output


def calibrate(races,provenance,from_year,to_year,seed,samples,stage,temperatures=(.15,.30,.50,.80)):
    from .cli import backtest,provenance_fields
    if type(from_year)!=int or type(to_year)!=int or not 2014<from_year<=to_year<=9999:
        raise ValueError('Invalid development interval')
    if not isinstance(temperatures,(tuple,list)) or not temperatures:raise ValueError('Supply candidate temperatures')
    configs=[replace(Config(),temperature=t) for t in temperatures]
    if len(set(temperatures))!=len(temperatures):raise ValueError('Duplicate candidate temperatures')
    # Future records are not passed to candidate scoring or inspected for outcomes.
    development=[r for r in races if r.year<=to_year]
    leaderboard=[]
    for config in configs:
        report=backtest(development,provenance,from_year,to_year,seed,samples,stage,config)
        leaderboard.append(dict(config=asdict(config),evaluated=report['evaluated'],summary=report['summary']))
    best=min(range(len(configs)),key=lambda i:leaderboard[i]['summary']['adaptive']['winner_log_loss'])
    artifact=dict(kind='calibration',schema_version=1,**provenance_fields(provenance,seed,samples,configs[best]),stage=stage,
                  development_from_year=from_year,development_to_year=to_year,
                  objective='mean winner_log_loss; first candidate wins exact ties',
                  candidates=leaderboard,selected_candidate=best,
                  baseline_policy='Fixed default temperature; baselines are never tuned with the adaptive model',
                  limitations=['Temperature selection only; no claim of calibrated probabilities or prospective validity.',
                               'Development scores are selection-biased. Reserve later years for evaluation.'])
    artifact['artifact_digest']=fingerprint(artifact)
    return artifact


def validate_artifact(artifact):
    if not isinstance(artifact,dict) or artifact.get('kind')!='calibration' or artifact.get('schema_version')!=1:
        raise ValueError('Unsupported calibration artifact')
    if artifact.get('artifact_digest')!=fingerprint(artifact):raise ValueError('Calibration artifact integrity mismatch')
    Config(**artifact['config'])
    if artifact.get('stage') not in ('grid','roster'):raise ValueError('Invalid calibration stage')
    first,last=artifact.get('development_from_year'),artifact.get('development_to_year')
    if type(first)!=int or type(last)!=int or not 2014<first<=last<=9999:raise ValueError('Invalid development interval')
    return artifact


def load_calibration(path):
    return validate_artifact(json.loads(Path(path).read_text(encoding='utf-8-sig')))


def validate_application(artifact,provenance,stage,year):
    validate_artifact(artifact)
    if provenance!=artifact['source']:raise ValueError('Source must match calibration source')
    if stage!=artifact['stage']:raise ValueError('Stage must match calibration stage')
    if year<=artifact['development_to_year']:raise ValueError('Calibrated predictions must follow development years')


def evaluate(races,provenance,artifact,from_year,to_year,seed,samples):
    from .cli import backtest
    validate_artifact(artifact)
    if type(from_year)!=int or from_year<=artifact['development_to_year']:
        raise ValueError('Evaluation must start after development ends')
    if provenance!=artifact['source']:raise ValueError('Evaluation source must match calibration source')
    report=backtest(races,provenance,from_year,to_year,seed,samples,artifact['stage'],Config(**artifact['config']))
    report.update(kind='evaluation',calibration_digest=artifact['artifact_digest'],
                  development_from_year=artifact['development_from_year'],development_to_year=artifact['development_to_year'],
                  evaluation_protocol='Locked hyperparameters; predict each race before updating ratings with its outcome. Earlier evaluation outcomes train later ratings.',
                  reliability=diagnostics(report['races']))
    return report
