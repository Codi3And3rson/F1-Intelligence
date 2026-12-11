import numpy as np
import pytest
import json
from dataclasses import asdict,replace
from f1engine.data import Entry,Race,load_request
from f1engine.model import RatingModel,ranking_distribution
from f1engine.cli import forecast,backtest,score
from f1engine.reference_kernel import global_reference,attribution_status

E=(Entry('a','x',1),Entry('b','x',2),Entry('c','y',3))
def race(i=1,year=2024):return Race(i,year,i,f'{year}-03-{i:02}','track','layout',E,(('a','x',1,'1',False),('b','x',2,'2',False),('c','y',3,'DNF',True)))
def test_distribution():
    p=ranking_distribution([1,0,-1],np.eye(3)*.1,42,2000);assert np.allclose(p.sum(0),1) and np.allclose(p.sum(1),1);assert p[0,0]>p[1,0]>p[2,0];assert np.array_equal(p,ranking_distribution([1,0,-1],np.eye(3)*.1,42,2000))
def test_invalid_covariance():
    with pytest.raises(ValueError):ranking_distribution([0,0,0],-np.eye(3))
def test_update():
    m=RatingModel();m.update(race());assert m.races==1 and m.last_date=='2024-03-01';assert np.linalg.eigvalsh(m.cov).min()>-1e-10;assert m.retirement_risk(E[2])>m.retirement_risk(E[0]);assert np.any(np.abs(m.cov-np.diag(np.diag(m.cov)))>1e-6)
def test_chronology():
    m=RatingModel();m.update(race(2));
    with pytest.raises(ValueError):m.update(race(1))
def test_cutoff():
    req={'date':'2024-03-02','stage':'grid'};a=forecast([race(1),race(2)],{},req,E,42,300);b=forecast([race(1)],{},req,E,42,300);assert a['results']==b['results'];assert a['training_races']==1

def test_backtest():
    r=backtest([race(1,2023),race(1,2024),race(2,2024)],{},2024,2024,42,300,'grid');assert r['evaluated']==2;assert [q['training_races'] for q in r['races']]==[1,2];assert all(q['training_through']<q['date'] for q in r['races'])
def test_regime():
    m=RatingModel();m.update(race(1,2025));prior=m.mean.copy();m.advance(2026);assert np.allclose(m.mean[1:],prior[1:]*m.cfg.regime_retention)
def test_roster():
    r=race();assert r.usable();assert not Race(r.id,r.year,r.round,r.date,r.circuit,r.layout,E[:-1],r.results).usable()
def test_scores():
    s=score(np.eye(3)*.99+np.ones((3,3))*.01/3,np.arange(3));assert s['winner_log_loss']<.01 and s['top_pick_correct']==1

def test_reference_kernel():
    x=np.eye(3);res=global_reference(x,np.zeros(3),np.ones(3),np.zeros(3),np.eye(3),x,np.ones(3));assert np.isclose(res['hypothesis_probability'].sum(),1);assert np.all(res['latent_variance']>=0);assert attribution_status(structurally_identifiable=False,independent_evidence=True,validated_for_regime=True)=='UNIDENTIFIABLE'
def test_uniform_tie_is_not_grid_leak():
    assert score(np.full((3,3),1/3),np.arange(3))['top_pick_correct']==pytest.approx(1/3)

@pytest.mark.parametrize('cutoff',['20240302','2024-W09-6','2024-03-02T00:00:00',20240302,None])
def test_reject_noncanonical_cutoff_before_training(tmp_path,cutoff):
    request={'date':cutoff,'stage':'grid','entries':[asdict(e) for e in E]}
    path=tmp_path/'request.json';path.write_text(json.dumps(request))
    with pytest.raises(ValueError):load_request(path)
    # Direct callers must get the same protection: compact dates otherwise
    # sort after later results and would train on future observations.
    with pytest.raises(ValueError):forecast([race(1),race(2),race(3)],{},request,E,42,100)

@pytest.mark.parametrize('grids',[(None,2,3),(None,None,None)])
def test_grid_stage_requires_complete_grid(tmp_path,grids):
    entries=tuple(replace(e,grid=g) for e,g in zip(E,grids))
    request={'date':'2024-03-02','stage':'grid','entries':[asdict(e) for e in entries]}
    path=tmp_path/'request.json';path.write_text(json.dumps(request))
    with pytest.raises(ValueError,match='complete grid'):load_request(path)
    with pytest.raises(ValueError,match='complete grid'):forecast([race()],{},request,entries,42,100)

def test_roster_stage_accepts_unknown_grid(tmp_path):
    entries=tuple(replace(e,grid=None) for e in E)
    request={'date':'2024-03-02','stage':'roster','entries':[asdict(e) for e in entries]}
    path=tmp_path/'request.json';path.write_text(json.dumps(request))
    parsed,loaded=load_request(path)
    report=forecast([race(),race(2),race(3)],{},parsed,loaded,42,100)
    assert report['training_through']=='2024-03-01'
    assert len(report['results'])==3

@pytest.mark.parametrize('bad_entry',[{'driver':7,'team':'x','grid':1},
                                    {'driver':' ','team':'x','grid':1},
                                    {'driver':'a','team':'x','grid':True},
                                    {'driver':'a','team':'x','grid':2}])
def test_invalid_request_entries(tmp_path,bad_entry):
    request={'date':'2024-03-02','stage':'grid','entries':[bad_entry,*[asdict(e) for e in E[1:]]]}
    path=tmp_path/'request.json';path.write_text(json.dumps(request))
    with pytest.raises(ValueError):load_request(path)

@pytest.mark.parametrize('stage',[None,'unknown'])
def test_request_requires_known_stage(tmp_path,stage):
    request={'date':'2024-03-02','stage':stage,'entries':[asdict(e) for e in E]}
    path=tmp_path/'request.json';path.write_text(json.dumps(request))
    with pytest.raises(ValueError,match='stage'):load_request(path)
