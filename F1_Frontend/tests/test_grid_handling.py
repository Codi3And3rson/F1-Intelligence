"""Official numbered slots and explicit pit lane survive the desktop workflow."""
import json
import os
import subprocess
from copy import deepcopy

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import pytest
pytest.importorskip('PySide6')
pytest.importorskip('pytestqt')
from app.core.state import normalize, read_json, validate_request, project_payload
from app.core.window import MainWindow
from app.services.engine import Engine, parse_report
from test_report_store import forecast


def request():
    return {'date':'2025-07-06', 'stage':'grid', 'entries':[
        {'driver':'one', 'team':'team', 'grid':1},
        {'driver':'three', 'team':'team', 'grid':3},
        {'driver':'pit', 'team':'team', 'grid':None, 'grid_status':'pit_lane'}]}


@pytest.fixture
def window(qtbot, tmp_path):
    w=MainWindow(normalize({'unsaved_warning':False}),tmp_path/'profile')
    qtbot.addWidget(w)
    yield w
    w.dirty=False


def test_known_slots_with_gap_and_pit_lane_are_valid():
    req=request()
    assert validate_request(req) is req
    assert [e['grid'] for e in req['entries']]==[1,3,None]


@pytest.mark.parametrize('change',[
    lambda r:r['entries'][1].update(grid=1),
    lambda r:r['entries'][2].update(grid=2),
    lambda r:r['entries'][2].update(grid_status='unknown'),
    lambda r:r['entries'][2].update(grid_status='PL'),
    lambda r:r['entries'][2].update(grid_status=False),
    lambda r:r['entries'][2].update(grid_status=[]),
    lambda r:r['entries'][2].pop('grid_status'),
])
def test_duplicate_unknown_and_contradictory_slots_rejected(change):
    req=request();change(req)
    with pytest.raises(ValueError):validate_request(req)


def test_request_roundtrip_and_roster_toggle_preserve_assignments(window):
    req=request();window.predictions.set_request(req)
    assert window.predictions.entries.item(2,2).text()=='Pit lane'
    assert window.predictions.request()==req
    window.predictions.entries.item(2,2).setText('PL')
    assert window.predictions.request()==req
    stage=window.predictions.stage
    stage.setCurrentIndex(stage.findData('roster'))
    assert window.predictions.request()=={**req,'stage':'roster'}
    stage.setCurrentIndex(stage.findData('grid'))
    assert window.predictions.request()==req
    window.predictions.entries.item(2,2).setText('Unknown')
    with pytest.raises(ValueError,match='unknown'):window.predictions.request()
    assert not window.predictions.run_button.isEnabled()
    assert 'unknown positions' in window.predictions.request_feedback.text()
    stage.setCurrentIndex(stage.findData('roster'))
    assert window.predictions.run_button.isEnabled()
    assert window.predictions.request()['entries'][2]=={'driver':'pit','team':'team','grid':None}


def test_history_preserves_numbered_gaps_and_distinguishes_unknown(window):
    data={'kind':'history','races':[[1,2025,1,'2025-07-06','silverstone',None]],
          'results':[], 'grids':[[1,'one','team',1,'1'],[1,'three','team',3,'3'],[1,'pit','team',None,'PL']]}
    page=window.pages['Historical Explorer'];page.set_data(parse_report(data,'history'))
    page.results.selectRow(0);page.use_grid()
    assert window.predictions.request()==dict(request(),event_id=1)
    data=deepcopy(data);data['grids'][2][4]=None
    page.set_data(data);page.results.selectRow(0);page.use_grid()
    req=window.predictions.request()
    assert req['stage']=='roster'
    assert [e['grid'] for e in req['entries']]==[1,3,None]
    assert window.predictions.entries.item(2,2).text()=='Unknown'
    data['grids'][1][3]=1
    page.set_data(data);page.results.selectRow(0);page.use_grid()
    assert 'duplicate grid position' in window.statusBar().currentMessage()


def test_history_position_text_validation():
    data={'kind':'history','races':[], 'results':[], 'grids':[[1,'pit','team',None,'PL']]}
    assert parse_report(data,'history') is data
    data['grids'][0][4]=123
    with pytest.raises(ValueError,match='historical status'):parse_report(data,'history')


def test_pit_lane_project_report_roundtrip(window, qtbot, tmp_path):
    report=forecast();req=request()
    report['request']=req;report['stage']='grid'
    report['limitations'].append('Pit-lane entrants receive no numbered-grid adjustment; no pit-lane penalty is modelled.')
    for row,entry in zip(report['results'],req['entries']):row.update(entry)
    window.apply_project(project_payload(req,'Prediction Centre',['Prediction Centre'],{'forecast':report}))
    window.project=tmp_path/'pit-lane.f1project';assert window.save_project()
    restored=MainWindow(normalize({'unsaved_warning':False}),tmp_path/'fresh',window.project)
    qtbot.addWidget(restored)
    assert restored.predictions.request()==req
    assert read_json(restored.reports['forecast'])==report
    assert restored.predictions.entries.item(2,2).text()=='Pit lane'
    assert 'no numbered-grid adjustment' in restored.predictions.report_details.toPlainText()
    assert restored.predictions.results.rowCount()==3
    restored.dirty=False


@pytest.fixture(scope='module')
def pinned_history():
    if not (os.getenv('F1_TEST_DATA') and os.getenv('F1_TEST_ENGINE')):
        pytest.skip('Provide local data and standalone engine paths')
    settings=normalize(dict(data_root=os.environ['F1_TEST_DATA'],engine_root=os.environ['F1_TEST_ENGINE'],
                            engine_python=os.getenv('F1_TEST_PYTHON',''),source_version='v2026.23.0'))
    exe,args,cwd=Engine(settings).command('history')
    completed=subprocess.run([exe,*args],cwd=cwd,capture_output=True,text=True,check=True,timeout=120)
    data=parse_report(json.loads(completed.stdout),'history')
    assert data['source']['version']=='v2026.23.0'
    return data


@pytest.mark.parametrize('race_id,when,numbered,pit_lane',[
    (1137,'2025-07-06',19,1), (1138,'2025-07-27',16,4), (1128,'2025-04-06',20,0)])
def test_pinned_historical_grid_roundtrip(window,pinned_history,race_id,when,numbered,pit_lane):
    page=window.pages['Historical Explorer'];page.set_data(pinned_history)
    page.search.setText(when);assert page.model.rowCount()==1
    page.results.selectRow(0);page.use_grid()
    req=window.predictions.request();assert req['stage']=='grid';assert req['date']==when
    entries={e['driver']:e for e in req['entries']}
    original=[g for g in pinned_history['grids'] if g[0]==race_id]
    assert len(entries)==len(original)==20
    assert sum(e['grid'] is not None for e in entries.values())==numbered
    assert sum(e.get('grid_status')=='pit_lane' for e in entries.values())==pit_lane
    for g in original:
        assert entries[g[1]]['grid']==g[3]
        assert (entries[g[1]].get('grid_status')=='pit_lane')==(g[4]=='PL')
    if race_id==1137:
        assert entries['franco-colapinto']=={'driver':'franco-colapinto','team':'alpine','grid':None,'grid_status':'pit_lane'}
        assert next(r[4] for r in pinned_history['results'] if r[0]==race_id and r[1]=='franco-colapinto')=='DNS'
