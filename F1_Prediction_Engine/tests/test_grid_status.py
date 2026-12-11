"""Numbered slots, pit-lane assignments and unknown positions are distinct."""
from dataclasses import asdict,replace
from pathlib import Path
import json
import os

import numpy as np
import pytest

from f1engine.data import Entry,load_races,load_request,read_source,validate_request
from f1engine.cli import forecast
from f1engine.model import RatingModel
from test_engine import E,race


def request(entries,stage='grid',date='2024-03-02'):
    return {'date':date,'stage':stage,'entries':[asdict(e) for e in entries]}


def test_pit_lane_keeps_numbered_gaps_and_has_no_raw_grid_adjustment(tmp_path):
    entries=(E[0],replace(E[1],grid=None,grid_status='pit_lane'),E[2])
    req=request(entries);path=tmp_path/'request.json';path.write_text(json.dumps(req))
    assert load_request(path)==(req,entries)
    model=RatingModel();design=model.design(entries)
    # The model centers every feature; recover its raw grid feature to check
    # the pit-lane entrant is zero rather than a fictitious last numbered slot.
    raw=np.array([1.,0.,-1.])
    np.testing.assert_allclose(design[:,0],raw-raw.mean())
    np.testing.assert_allclose(model.design(entries,False)[:,0],0)
    report=forecast([race()],{},req,entries,42,300)
    assert {r['driver']:r['grid'] for r in report['results']}=={'a':1,'b':None,'c':3}
    pit=next(r for r in report['results'] if r['driver']=='b')
    assert pit['grid_status']=='pit_lane' and len(pit['position_probabilities'])==3
    assert any('no numbered-grid adjustment' in item and 'no pit-lane penalty' in item for item in report['limitations'])


@pytest.mark.parametrize('entry',[
    Entry('b','x',1), # duplicate of a, even with another entrant assigned PL
    Entry('b','x',None), # genuinely unknown, not pit lane
    Entry('b','x',2,'pit_lane'),
    Entry('b','x',None,'unknown'),
    Entry('b','x',None,'PL'),
    Entry('b','x',None,False),
    Entry('b','x',None,[]),
])
def test_invalid_mixed_grid_is_rejected_in_file_and_direct_calls(tmp_path,entry):
    entries=(E[0],entry,replace(E[2],grid=None,grid_status='pit_lane'))
    req=request(entries);path=tmp_path/'request.json';path.write_text(json.dumps(req))
    with pytest.raises(ValueError):load_request(path)
    with pytest.raises(ValueError):forecast([race()],{},req,entries,42,100)


def test_multiple_pit_lane_and_unknown_roster_positions_remain_in_field():
    entries=(E[0],replace(E[1],grid=None,grid_status='pit_lane'),replace(E[2],grid=None,grid_status='pit_lane'))
    assert validate_request(request(entries))[1]==entries
    unknown=tuple(replace(e,grid=None,grid_status=None) for e in entries)
    mixed=forecast([race()],{},request(entries,'roster'),entries,42,300)
    roster=forecast([race()],{},request(unknown,'roster'),unknown,42,300)
    assert len(mixed['results'])==3
    assert [(r['driver'],r['position_probabilities']) for r in mixed['results']]==[(r['driver'],r['position_probabilities']) for r in roster['results']]


def test_legacy_numbered_requests_and_result_shape_are_unchanged():
    legacy={'date':'2024-03-02','stage':'grid','entries':[{'driver':e.driver,'team':e.team,'grid':e.grid} for e in E]}
    assert validate_request(legacy)[1]==E
    report=forecast([race()],{},legacy,E,42,300)
    explicit=forecast([race()],{},request(E),E,42,300)
    assert report['results']==explicit['results']
    assert all('grid_status' not in row for row in report['results'])
    assert report['request']==legacy
    assert not any('Pit-lane' in item for item in report['limitations'])


@pytest.fixture(scope='module')
def pinned_history():
    engine=Path(__file__).resolve().parents[1]
    configured=os.getenv('F1_TEST_DATA')
    data_root=Path(configured).expanduser().resolve() if configured else engine.parent
    if not configured and not (data_root/'MANIFESTS'/'F1-SRC-008.json').is_file():
        pytest.skip('Set F1_TEST_DATA to your verified local F1DB data root')
    db,provenance=read_source(data_root,engine/'cache',version='v2026.23.0')
    assert provenance['version']=='v2026.23.0'
    return load_races(db),provenance


@pytest.mark.parametrize('race_id,numbered,pit_lane',[(1137,19,1),(1138,16,4),(1128,20,0)])
def test_pinned_2025_grids(pinned_history,race_id,numbered,pit_lane):
    races,provenance=pinned_history;event=next(r for r in races if r.id==race_id)
    assert len(event.entries)==20
    assert sum(e.grid is not None for e in event.entries)==numbered
    assert sum(e.grid_status=='pit_lane' for e in event.entries)==pit_lane
    assert sum(e.grid is None and e.grid_status is None for e in event.entries)==0
    req=request(event.entries,date=event.date)
    assert validate_request(req)[1]==event.entries
    report=forecast(races,provenance,req,event.entries,42,300)
    assert len(report['results'])==20 and report['training_through']<event.date
    assert {r['driver']:r['grid'] for r in report['results']}=={e.driver:e.grid for e in event.entries}
    if race_id==1137:
        colapinto=next(e for e in event.entries if e.driver=='franco-colapinto')
        assert colapinto.grid is None and colapinto.grid_status=='pit_lane'
        assert next(r for r in event.results if r[0]==colapinto.driver)[3]=='DNS'
        assert any(r['driver']==colapinto.driver for r in report['results'])


@pytest.mark.parametrize('stage',['grid','roster'])
def test_silverstone_result_and_later_outcomes_never_enter_training(pinned_history,stage):
    races,provenance=pinned_history;event=next(r for r in races if r.id==1137)
    req=request(event.entries,stage,event.date)
    full=forecast(races,provenance,req,event.entries,42,300)
    before=forecast([r for r in races if r.date<event.date],provenance,req,event.entries,42,300)
    assert full['results']==before['results']
    assert full['training_races']==before['training_races']
    assert full['training_through']==before['training_through']=='2025-06-29'
