import os
from pathlib import Path
import argparse,json,datetime,uuid,time
from dataclasses import asdict
import numpy as np
from . import __version__
from .data import read_source,load_races,load_request,validate_request,sha256
from .model import RatingModel,ranking_distribution,Config,validate_simulation

HOME=Path(__file__).resolve().parents[1]
def write_report(data,output=None):
    path=Path(output) if output else HOME/'outputs'/f'{data["kind"]}-{uuid.uuid4().hex[:12]}.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8') as f:json.dump(data,f,indent=2,allow_nan=False)
    print('Saved:',path);return path

def score(p,actual):
    n=len(actual);winner=(actual==0).astype(float); truth=np.eye(n)[actual]; expected=p@np.arange(1,n+1)
    return dict(winner_log_loss=float(-np.log(p[actual==0,0][0])),winner_brier=float(np.sum((p[:,0]-winner)**2)),ranked_probability_score=float(np.mean(np.sum((np.cumsum(p,axis=1)[:,:-1]-np.cumsum(truth,axis=1)[:,:-1])**2,axis=1)/(n-1))),rank_mae=float(np.mean(abs(expected-(actual+1)))),top_pick_correct=float(np.isclose(p[np.argmin(actual),0],p[:,0].max(),rtol=0,atol=1e-14)/np.isclose(p[:,0],p[:,0].max(),rtol=0,atol=1e-14).sum()))

def baseline(entries,model,kind,seed,samples,use_grid=True):
    n=len(entries)
    if kind=='uniform':return np.full((n,n),1/n)
    if kind=='grid':m=np.array([1-2*(e.grid-1)/(n-1) if e.grid is not None and use_grid else 0. for e in entries])*.65
    else:m=np.array([model.recent.get(e.driver,0.) for e in entries])
    return ranking_distribution(m,np.zeros((n,n)),seed,samples,Config().temperature)

def provenance_fields(provenance,seed,samples,config=Config()):
    return {'engine_version':__version__,'source':provenance,'created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'seed':seed,'samples':samples,'config':asdict(config),'validation_scope':'Retrospective event-order only; historical source publication times and grid revisions not independently reconstructed. Not a certified real-time forecast.'}

def backtest(races,provenance,from_year,to_year,seed,samples,stage,config=Config()):
    validate_simulation(seed,samples)
    if stage not in ('grid','roster'):raise ValueError('Unknown stage')
    if type(from_year)!=int or type(to_year)!=int or to_year>9999:raise ValueError('Invalid evaluation years')
    races=validate_history(races)
    if not 2014<from_year<=to_year:raise ValueError('Require 2015 or later evaluation and valid interval')
    model=RatingModel(config);rows=[];skipped=[];grid=stage=='grid';start=time.perf_counter()
    for r in races:
        if r.year>to_year:break
        if not r.usable() or (model.last_date is not None and r.date<=model.last_date):
            skipped.append({'id':r.id,'date':r.date,'reason':'roster/result mismatch, invalid classification, or same-day ordering'});continue
        model.advance(r.year)
        if r.year>=from_year:
            if model.races==0:raise ValueError('No training history')
            actual_map={(d,t):i for i,(d,t,*_) in enumerate(sorted(r.results,key=lambda row:row[2]))};actual=np.array([actual_map[(e.driver,e.team)] for e in r.entries]);m,c=model.predict(r.entries,grid)
            ps={'adaptive':ranking_distribution(m,c,seed+r.id,samples,model.cfg.temperature),'uniform':baseline(r.entries,model,'uniform',seed+r.id,samples,grid),'recent':baseline(r.entries,model,'recent',seed+r.id,samples,grid)}
            if grid:ps['grid']=baseline(r.entries,model,'grid',seed+r.id,samples,grid)
            rows.append({'race_id':r.id,'year':r.year,'date':r.date,'training_races':model.races,'training_through':model.last_date,'metrics':{k:score(p,actual) for k,p in ps.items()},'entrants':[e.driver for e in r.entries],'actual_rank':(actual+1).tolist(),'probabilities':{k:p.tolist() for k,p in ps.items()}})
        model.update(r)
    if not rows:raise ValueError('No eligible races to evaluate')
    def aggregate(rs):return {k:{m:float(np.mean([r['metrics'][k][m] for r in rs])) for m in rs[0]['metrics'][k]} for k in rs[0]['metrics']}
    summary=aggregate(rows);rng=np.random.default_rng(seed+987);indices=rng.integers(0,len(rows),size=(4000,len(rows)));ci={}
    for k in summary:
        if k=='adaptive':continue
        delta=np.array([r['metrics'][k]['winner_log_loss']-r['metrics']['adaptive']['winner_log_loss'] for r in rows]);ci[k]=dict(mean=float(delta.mean()),race_bootstrap_95=np.quantile(delta[indices].mean(axis=1),[.025,.975]).tolist())
    return dict(kind='backtest',**provenance_fields(provenance,seed,samples,config),stage=stage,from_year=from_year,to_year=to_year,evaluated=len(rows),skipped=skipped,summary=summary,by_year={str(y):aggregate([r for r in rows if r['year']==y]) for y in sorted({r['year'] for r in rows})},winner_log_loss_improvement_vs=ci,elapsed_seconds=time.perf_counter()-start,races=rows)

def forecast(races,provenance,request,entries,seed,samples,config=Config()):
    validate_simulation(seed,samples)
    races=validate_history(races)
    request,entries=validate_request(request,entries)
    model=RatingModel(config);date=request['date'];year=int(date[:4]);stage=request.get('stage','grid')
    if stage not in ('grid','roster'):raise ValueError('Unknown stage')
    for r in races:
        if r.date>=date:break
        if r.usable() and (model.last_date is None or r.date>model.last_date):model.update(r)
    if not model.races:raise ValueError('No earlier results')
    model.advance(year);m,c=model.predict(entries,stage=='grid');p=ranking_distribution(m,c,seed,samples,model.cfg.temperature)
    result=[]
    for i,e in enumerate(entries):
        # Keep legacy numbered/unknown result rows unchanged; status is additive
        # only for explicit pit-lane assignments.
        entry=asdict(e)
        if e.grid_status is None:entry.pop('grid_status')
        result.append(dict(**entry,win=float(p[i,0]),podium=float(p[i,:3].sum()),expected_position=float(p[i]@np.arange(1,len(entries)+1)),position_probabilities=p[i].tolist(),separate_retirement_indicator_probability=model.retirement_risk(e),driver_seen=e.driver in model.recent,constructor_seen=e.team in model.retire))
    limitations=['User-supplied entrant roster and grid assumed correct as of cutoff.','Position distribution models source display order, including nonfinishers; not a lap or physical simulation.','Probabilities uncalibrated; no live data, tyre, weather, telemetry or strategy features.']
    if stage=='grid' and any(e.grid_status=='pit_lane' for e in entries):
        limitations.append('Pit-lane entrants remain in the forecast with no numbered-grid adjustment; no pit-lane penalty is modeled. Known official slots retain the existing grid adjustment without renumbering gaps.')
    return dict(kind='forecast',**provenance_fields(provenance,seed,samples,config),request=request,stage=stage,training_races=model.races,training_through=model.last_date,results=sorted(result,key=lambda x:x['expected_position']),retirement_note='Team-level smoothed historical retirement indicator, not a mechanical-only risk or jointly simulated with rank.',attribution_status='NOT_ESTABLISHED',limitations=limitations)

def validate_history(races):
    races=list(races)
    previous=None
    for race in races:
        if type(race.year)!=int or datetime.date.fromisoformat(race.date).isoformat()!=race.date or int(race.date[:4])!=race.year:
            raise ValueError('Invalid race year/date')
        if type(race.id)!=int or race.id<0:raise ValueError('Invalid race ID')
        if previous is not None and race.date<previous:raise ValueError('History must be chronological')
        previous=race.date
    return races

def main(argv=None):
    p=argparse.ArgumentParser(description='Offline F1 prediction engine');p.add_argument('--data-root',type=Path,default=HOME.parent);p.add_argument('--version');p.add_argument('--seed',type=int,default=42);p.add_argument('--samples',type=int,default=8192);p.add_argument('--output');p.add_argument('--calibration',type=Path);sub=p.add_subparsers(dest='command',required=True)
    sub.add_parser('inspect');b=sub.add_parser('backtest');b.add_argument('--from-year',type=int,default=2025);b.add_argument('--to-year',type=int,default=2026);b.add_argument('--stage',choices=['grid','roster'],default='grid');f=sub.add_parser('predict');f.add_argument('--request',required=True)
    c=sub.add_parser('calibrate');c.add_argument('--from-year',type=int,required=True);c.add_argument('--to-year',type=int,required=True);c.add_argument('--stage',choices=['grid','roster'],required=True)
    e=sub.add_parser('evaluate');e.add_argument('--from-year',type=int,required=True);e.add_argument('--to-year',type=int,required=True)
    args=p.parse_args(argv)
    validate_simulation(args.seed,args.samples)
    from .calibration import calibrate,evaluate,load_calibration,validate_application
    artifact=load_calibration(args.calibration) if args.calibration else None
    config=Config(**artifact['config']) if artifact else Config()
    if args.command=='evaluate' and artifact is None:p.error('evaluate requires --calibration')
    if args.command in ('calibrate','inspect') and artifact is not None:p.error('--calibration is not used by this command')
    db,prov=read_source(args.data_root,Path(os.getenv('F1_ENGINE_CACHE', HOME/'cache')),args.version);races=load_races(db)
    if artifact is not None and args.command=='backtest':validate_application(artifact,prov,args.stage,args.from_year)
    if args.command=='predict':
        req,entries=load_request(args.request)
        if artifact is not None:validate_application(artifact,prov,req['stage'],int(req['date'][:4]))
    if args.command=='inspect':data=dict(kind='inspect',source=prov,races=len(races),usable=sum(r.usable() for r in races),years=sorted({r.year for r in races}),latest=max(r.date for r in races));print(json.dumps(data,indent=2));return
    if args.command=='calibrate':data=calibrate(races,prov,args.from_year,args.to_year,args.seed,args.samples,args.stage)
    elif args.command=='evaluate':data=evaluate(races,prov,artifact,args.from_year,args.to_year,args.seed,args.samples)
    elif args.command=='backtest':data=backtest(races,prov,args.from_year,args.to_year,args.seed,args.samples,args.stage,config);print(json.dumps(data['summary'],indent=2))
    else:
        data=forecast(races,prov,req,entries,args.seed,args.samples,config);print('\n'.join(f'{r["driver"]:24} win {r["win"]:7.2%} podium {r["podium"]:7.2%} mean rank {r["expected_position"]:5.2f}' for r in data['results']))
    if artifact is not None:data['calibration_artifact_sha256']=sha256(args.calibration)
    write_report(data,args.output)
if __name__=='__main__':main()
