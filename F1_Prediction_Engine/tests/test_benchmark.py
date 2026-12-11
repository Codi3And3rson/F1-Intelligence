"""Benchmark isolation, chronology and sparse-history regressions."""
from dataclasses import replace
import copy
import numpy as np
import pytest
from f1engine.benchmark import (RecentEvidence, ShrinkageSpec, benchmark,
                                predict_stages, shrink_prediction)
from f1engine.cli import backtest, baseline
from f1engine.data import Entry
from f1engine.model import RatingModel
from test_engine import E, race

def trained(year=2024):
    model=RatingModel(); evidence=RecentEvidence()
    for i in range(1,7):
        r=race(i,year); model.update(r); evidence.update(r)
    return model,evidence

def test_driver_team_change_reduces_evidence_and_preserves_identity():
    model,evidence=trained()
    unchanged=E[0]; transfer=replace(E[0],team='y')
    before=evidence.exposure(unchanged); after=evidence.exposure(transfer)
    assert before['driver_current_tenure_exposure']>0
    assert after['driver_current_tenure_exposure']==0
    assert after['driver_weight']<before['driver_weight']
    entries=(transfer,*E[1:])
    _,_,details=shrink_prediction(model,entries,evidence)
    assert details[0]['driver']=='a' and details[0]['constructor']=='y'
    field=np.mean([model.mean[model.ids['d:'+e.driver]] for e in entries])
    d=details[0]
    assert abs(d['adjusted_driver_mean']-field)<abs(d['original_driver_mean']-field)
    # Once observed on the new team, evidence builds from the new tenure only.
    changed=replace(race(7),entries=entries,
                    results=(('a','y',1,'1',False),('b','x',2,'2',False),('c','y',3,'DNF',True)))
    evidence.update(changed)
    assert evidence.exposure(transfer)['driver_current_tenure_exposure']==1

def test_rookie_no_history_gets_field_driver_mean_and_valid_probabilities():
    model,evidence=trained()
    entries=(Entry('rookie','new_team',1),E[1],E[2])
    ps,details=predict_stages(model,evidence,entries,42,200)
    rookie=details[0]
    assert rookie['driver_effective_exposure']==0 and rookie['driver_weight']==0
    assert rookie['constructor_exposure']==0 and rookie['constructor_weight']==0
    expected=np.mean([model.mean[model.ids['d:'+e.driver]] for e in entries])
    assert rookie['adjusted_driver_mean']==pytest.approx(expected)
    for stage in ps.values():
        for p in stage.values():
            assert np.isfinite(p).all() and (p>0).all()
            np.testing.assert_allclose(p.sum(0),1)
            np.testing.assert_allclose(p.sum(1),1)

def test_pit_lane_starter_retained_with_no_numbered_grid_imputation():
    model,evidence=trained()
    entries=(E[0],replace(E[1],grid=None,grid_status='pit_lane'),E[2])
    ps,_=predict_stages(model,evidence,entries,42,200)
    expected=baseline(entries,model,'grid',42,200,True)
    np.testing.assert_array_equal(ps['post_grid']['grid_only'],expected)
    assert all(p.shape==(3,3) for stage in ps.values() for p in stage.values())
    raw=np.array([1.,0.,-1.])
    np.testing.assert_allclose(model.design(entries)[:,0],raw-raw.mean())
    unknown=tuple(replace(e,grid=None,grid_status=None) for e in entries)
    hidden,_=predict_stages(model,evidence,unknown,42,200)
    for method in ps['pre_grid']:
        np.testing.assert_array_equal(ps['pre_grid'][method],hidden['pre_grid'][method])

def test_shrinkage_does_not_mutate_fitted_control_or_covariance():
    model,evidence=trained();model.design(E)
    mean=model.mean.copy();cov=model.cov.copy();recent=copy.deepcopy(model.recent)
    _,expected_cov=model.predict(E,False)
    _,actual_cov,_=shrink_prediction(model,E,evidence)
    np.testing.assert_array_equal(model.mean,mean)
    np.testing.assert_array_equal(model.cov,cov)
    np.testing.assert_array_equal(actual_cov,expected_cov)
    assert model.recent==recent

def test_regulation_reset_clears_counts_including_multiyear_gap():
    model,evidence=trained(2025)
    assert evidence.exposure(E[0])['driver_weight']>0
    model.advance(2027);evidence.advance(2027)
    assert evidence.exposure(E[0])['driver_weight']==0
    assert evidence.exposure(E[0])['constructor_weight']==0
    m,_,_=shrink_prediction(model,E,evidence)
    # Equal component field means imply no entrant mean advantage.
    np.testing.assert_allclose(m,0,atol=1e-15)

def test_constructor_exposure_is_per_weekend_and_window_is_bounded():
    _,evidence=trained()
    assert evidence.exposure(E[0])['constructor_exposure']==evidence.exposure(E[2])['constructor_exposure']
    for i in range(7,12): evidence.update(race(i))
    assert len(evidence.history)==8
    assert evidence.exposure(E[0])['driver_recent_exposure']<8

def test_control_and_baselines_exactly_match_existing_replays():
    races=[replace(race(1,2023),id=100),race(1,2024),race(2,2024)]
    result=benchmark(races,{},2024,2024,42,100)
    for stage,legacy_stage,baseline_name,legacy_name in [('pre_grid','roster','recent_form','recent'),('post_grid','grid','grid_only','grid')]:
        legacy=backtest(races,{},2024,2024,42,100,legacy_stage)
        assert [r['race_id'] for r in result['races']]==[r['race_id'] for r in legacy['races']]
        for new,old in zip(result['races'],legacy['races']):
            assert new['probabilities'][stage]['control']==old['probabilities']['adaptive']
            assert new['probabilities'][stage][baseline_name]==old['probabilities'][legacy_name]
            for metric,value in new['metrics'][stage]['control'].items():
                assert value==old['metrics']['adaptive'][metric]

def test_target_and_future_outcomes_do_not_enter_predictions():
    history=[replace(race(1,2023),id=100),race(1,2024),race(2,2024)]
    altered=[history[0]]+[replace(r,results=tuple((d,t,4-rank,str(4-rank),flag) for d,t,rank,status,flag in r.results)) for r in history[1:]]
    a=benchmark(history,{},2024,2024,42,100)
    b=benchmark(altered,{},2024,2024,42,100)
    assert a['races'][0]['probabilities']==b['races'][0]['probabilities']
    assert a['races'][0]['shrinkage']==b['races'][0]['shrinkage']
    prefix=benchmark(history[:2],{},2024,2024,42,100)
    assert prefix['races']==a['races'][:1]
    assert all(r['training_through']<r['date'] for r in a['races'])
    assert a['races']==benchmark(history,{},2024,2024,42,100)['races']

def test_common_population_and_reviewed_diagnostic_labels():
    history=[replace(race(1,y),id=y) for y in (2024,2025,2026)]
    result=benchmark(history,{},2025,2026,42,100)
    assert result['evaluated']==2
    assert result['cohorts']['previously_reviewed_diagnostics_2025_2026']['races']==2
    assert 'not a fresh holdout' in result['protocol']['evaluation_status']
    assert set(result['summary']['post_grid'])=={'control','grid_only'}
    assert set(result['summary']['pre_grid'])=={'control','recent_form','sparse_shrinkage'}

def test_unknown_post_grid_excludes_same_race_in_both_stages():
    target=replace(race(2,2024),entries=(replace(E[0],grid=None),*E[1:]))
    result=benchmark([replace(race(1,2023),id=100),race(1,2024),target],{},2024,2024,42,100)
    assert result['evaluated']==1 and result['skipped'][0]['race_id']==2

@pytest.mark.parametrize('bad',[{'window_races':0},{'prior_races':0},{'transfer_retention':1.1},{'half_life_races':float('nan')}])
def test_invalid_candidate_settings(bad):
    with pytest.raises(ValueError): ShrinkageSpec(**bad)
