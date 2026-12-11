from dataclasses import replace,asdict
import copy
import numpy as np
import pytest
from test_engine import race,E
from f1engine.model import Config,RatingModel,ranking_distribution
from f1engine.cli import backtest,forecast
from f1engine.calibration import calibrate,evaluate,diagnostics,validate_artifact,validate_application


def test_multi_season_gap_matches_annual_steps():
    a=RatingModel();a.update(race(1,2016));b=copy.deepcopy(a)
    a.advance(2027)
    for year in range(2017,2028):b.advance(year)
    np.testing.assert_allclose(a.mean,b.mean)
    np.testing.assert_allclose(a.cov,b.cov)
    assert a.retire==b.retire and a.recent==b.recent
    assert np.linalg.eigvalsh(a.cov).min()>=0
    assert a.mean[0]==b.mean[0]


@pytest.mark.parametrize('kwargs',[{'temperature':0},{'driver_prior_var':-1},{'season_retention':1.1},
    {'regime_retention':-1},{'drift_var':-1},{'grid_prior_mean':float('nan')},{'robust_clip':True},
    {'observation_var':'0.5'},{'team_prior_var':float('inf')}])
def test_invalid_config(kwargs):
    with pytest.raises(ValueError):Config(**kwargs)


@pytest.mark.parametrize('seed,samples',[(True,100),(-1,100),(1.2,100),(42,100.5),(42,True),(42,99),(42,1000001)])
def test_simulation_validation(seed,samples):
    with pytest.raises(ValueError):ranking_distribution([0,0,0],np.eye(3),seed,samples)
    with pytest.raises(ValueError):backtest([],{},2024,2024,seed,samples,'grid')


def test_request_agreement_and_history():
    request={'date':'2024-03-03','stage':'grid','entries':[asdict(e) for e in E]}
    with pytest.raises(ValueError,match='disagree'):forecast([race()],{},request,tuple(replace(e,team='other') for e in E),42,100)
    with pytest.raises(ValueError,match='chronological'):forecast([race(2),race(1)],{},request,E,42,100)
    with pytest.raises(ValueError,match='stage'):backtest([race()],{},2024,2024,42,100,'typo')
    with pytest.raises(ValueError):ranking_distribution([[0],[0],[0]],np.eye(3))


def history():return [race(1,y) for y in range(2018,2025)]


def test_selection_independent_of_future_and_evaluation_locked():
    races=history();artifact=calibrate(races,{},2019,2021,42,100,'roster',(.3,.8))
    changed=races[:4]+[replace(r,results=tuple((d,t,4-rank,str(4-rank),flag) for d,t,rank,status,flag in r.results)) for r in races[4:]]
    second=calibrate(changed,{},2019,2021,42,100,'roster',(.3,.8))
    assert artifact['config']==second['config'] and artifact['candidates']==second['candidates']
    before=copy.deepcopy(artifact)
    result=evaluate(races,{},artifact,2022,2024,42,100)
    assert artifact==before and result['config']==artifact['config']
    assert result['evaluated']==3 and result['stage']=='roster'
    assert all(r['training_through']<r['date'] for r in result['races'])
    for model in result['reliability'].values():
        assert sum(b['count'] for b in model['bins'])==9
        assert 0<=model['expected_calibration_error']<=1
    with pytest.raises(ValueError,match='after development'):evaluate(races,{},artifact,2021,2024,42,100)
    with pytest.raises(ValueError,match='source'):evaluate(races,{'sha256':'changed'},artifact,2022,2024,42,100)
    artifact['config']['temperature']=99
    with pytest.raises(ValueError,match='integrity'):validate_artifact(artifact)


def test_fixed_baselines_and_report_config():
    a=backtest(history(),{},2023,2024,42,100,'grid',Config(temperature=.15))
    b=backtest(history(),{},2023,2024,42,100,'grid',Config(temperature=.8))
    assert a['config']['temperature']==.15 and b['config']['temperature']==.8
    for x,y in zip(a['races'],b['races']):
        for name in ('uniform','recent','grid'):assert x['probabilities'][name]==y['probabilities'][name]


def test_reliability_known_values():
    result=diagnostics([{'probabilities':{'adaptive':[[.8,.1,.1],[.1,.8,.1],[.1,.1,.8]]},'actual_rank':[1,2,3]}])
    assert result['adaptive']['expected_calibration_error']==pytest.approx(.4/3)


def test_calibrated_application_guards():
    artifact=calibrate(history(),{},2019,2021,42,100,'roster',(.3,))
    validate_application(artifact,{},'roster',2022)
    for source,stage,year in [({},'grid',2022),({},'roster',2021),({'changed':True},'roster',2022)]:
        with pytest.raises(ValueError):validate_application(artifact,source,stage,year)


def test_cli_pipeline_roundtrip(tmp_path,monkeypatch):
    from f1engine import cli
    monkeypatch.setattr(cli,'read_source',lambda *args:('unused',{}))
    monkeypatch.setattr(cli,'load_races',lambda *args:history())
    artifact=tmp_path/'calibration.json';output=tmp_path/'evaluation.json'
    cli.main(['--samples','100','--output',str(artifact),'calibrate','--from-year','2019','--to-year','2021','--stage','roster'])
    cli.main(['--samples','100','--calibration',str(artifact),'--output',str(output),'evaluate','--from-year','2022','--to-year','2024'])
    import json
    result=json.loads(output.read_text())
    assert result['kind']=='evaluation' and len(result['calibration_artifact_sha256'])==64
    with pytest.raises(FileExistsError):cli.write_report(result,output)
