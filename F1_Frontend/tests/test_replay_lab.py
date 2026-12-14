import hashlib
import json
import os
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from app.core.state import normalize
from app.core.window import MainWindow
from app.services import replay_lab as data

SHARP=[[.68,.22,.10],[.22,.65,.13],[.10,.13,.77]]
FLAT=[[.28,.53,.19],[.52,.24,.24],[.20,.23,.57]]

def example():
    truth=(2,3,1)
    row=dict(race_id=1172,year=2026,date='2026-12-06',training_through='2026-11-29',
             training_races=270,per_race_seed=1214,entries=[
                 {'driver':d,'team':f'team-{i}','grid':i,'grid_status':None}
                 for i,d in enumerate(('first-driver','second-driver','winner-actual'),1)],
             actual_rank=list(truth))
    row['probabilities']={stage:{m:list(map(list,SHARP if m=='control' else FLAT)) for m in methods}
                          for stage,methods in data.STAGES.items()}
    row['metrics']={}
    for stage,methods in data.STAGES.items():
        by={}
        for name in methods:
            r=data.score_method(data.Forecast(name,row['probabilities'][stage][name]),truth)
            by[name]=dict(winner_log_loss=r.log_loss,top_pick_correct=r.credit,rank_mae=r.rank_mae)
        row['metrics'][stage]=by
    return dict(kind='stage_benchmark',schema_version=1,samples=8192,
                source=dict(version='v2026.23.0',database_sha256='a'*64),races=[row],skipped=[])

def archive(tmp_path,obj=None):
    p=tmp_path/'stage.json'
    p.write_text(json.dumps(example() if obj is None else obj),encoding='utf-8')
    return p

def test_protocol_lock_does_not_contain_target_results(tmp_path):
    p=archive(tmp_path)
    a=data.read_archive(p)
    r=a.replays[0]
    lock=data.stage_manifest(a,r,'pre_grid')
    dest=data.save_lock(tmp_path/'locks',lock)
    saved=json.loads(dest.read_text())
    assert a.sha256==hashlib.sha256(p.read_bytes()).hexdigest()==saved['archive_sha256']
    assert not {'actual_rank','winner','metrics','race_results'} & saved.keys()
    assert all('grid' not in item for item in saved['entries'])
    assert saved['methods'][0]['matrix_sha256']==data.digest(r.forecasts('pre_grid')[0].grid)
    actual, scores=a.reveal(r,'pre_grid')
    assert actual==(2,3,1)
    assert scores[0].credit==0

@pytest.mark.parametrize(('change','match'),[
    (lambda r: r['entries'].pop(),'entrant list|lineup|grid'),
    (lambda r: r['entries'][1].update(driver=r['entries'][0]['driver']),'Duplicate driver'),
    (lambda r: r['entries'][1].update(grid=None),'Missing starting assignment'),
    (lambda r: r['probabilities']['post_grid'].pop('grid_only'),'lineup'),
    (lambda r: r['probabilities']['post_grid']['grid_only'][0].__setitem__(0,float('nan')),'invalid probability'),
    (lambda r: r.update(actual_rank=[1,1,3]),'Actual finish order'),
    (lambda r: r.update(training_through='2026-12-06'),'strictly earlier'),
    (lambda r: r.update(date='2026-12-06T00:00:00'),'date'),
])
def test_fail_closed_on_bad_archive(tmp_path,change,match):
    obj=example()
    change(obj['races'][0])
    with pytest.raises(ValueError,match=match):
        data.read_archive(archive(tmp_path,obj))

def test_swapped_probability_rows_rejected_on_reveal(tmp_path):
    obj=example()
    p=obj['races'][0]['probabilities']['post_grid']['control']
    p[0],p[-1]=p[-1],p[0]
    a=data.read_archive(archive(tmp_path,obj))
    with pytest.raises(ValueError,match='Saved scores do not match'):
        a.reveal(a.replays[0],'post_grid')

@pytest.fixture
def workspace(qtbot,tmp_path,monkeypatch):
    for key in ('F1_ASK_ENABLED','F1_ASK_EVIDENCE','F1_ASK_MODEL','F1_ASK_SERVER','F1_ASK_PORT'):
        monkeypatch.delenv(key,raising=False)
    w=MainWindow(normalize({'data_root':str(tmp_path),'restore_session':False,'autosave':False}),tmp_path/'profile')
    qtbot.addWidget(w)
    w.show_home()
    w.show()
    w.home.advanced.click()
    item=w.navigation_items['Replay Lab']
    w.navigation.itemClicked.emit(item)
    assert w.tabs.currentWidget() is w.replay_lab and w.replay_lab.isVisible()
    return w

def test_reveal_gate_and_stage_switch(workspace, tmp_path, qtbot):
    w=workspace
    lab=w.replay_lab
    assert lab.load(archive(tmp_path))
    assert 'Abu Dhabi' in lab.event.currentText()
    assert lab.forecasts.rowCount()==3
    assert not lab.reveal.isEnabled()
    lab.reveal_result()  # Direct call must obey the same lock.
    assert not lab.actual.isVisible() and lab.actual.rowCount()==0
    assert 'Actual result hidden' in lab.result_text.text()
    qtbot.mouseClick(lab.lock,Qt.MouseButton.LeftButton)
    assert lab.reveal.isEnabled() and lab.receipt.is_file()
    assert lab.actual.rowCount()==0
    qtbot.mouseClick(lab.reveal,Qt.MouseButton.LeftButton)
    assert 'Actual winner: Winner Actual' in lab.result_text.text()
    assert lab.actual.rowCount()==3 and lab.actual.isVisible()
    assert lab.actual.item(0,1).text()=='Winner Actual'
    lab.stage.setCurrentIndex(lab.stage.findData('pre_grid'))
    assert lab.forecasts.isColumnHidden(6)
    assert all(lab.forecasts.item(i,6).text()=='' for i in range(lab.forecasts.rowCount()))
    assert not lab.reveal.isEnabled()
    assert lab.actual.rowCount()==0 and not lab.actual.isVisible()
    assert 'Actual result hidden' in lab.result_text.text()
    assert not w.dirty and w.process is None
    lab.tabs.setCurrentWidget(lab.season_view)
    assert lab.season_table.rowCount()==0
    qtbot.mouseClick(lab.season_score,Qt.MouseButton.LeftButton)
    assert '1 matched race.' in lab.season_text.text()
    assert lab.season_table.rowCount()==2

def test_missing_or_mismatched_archive_clears_prior_results(workspace,tmp_path):
    lab=workspace.replay_lab
    assert lab.load(archive(tmp_path))
    lab.lock_forecast();lab.reveal_result()
    assert lab.actual.rowCount()==3
    assert not lab.load(tmp_path/'no-such-file.json')
    assert lab.forecasts.rowCount()==lab.actual.rowCount()==0 and not lab.reveal.isEnabled()
    bad=example()
    bad['races'][0]['probabilities']['pre_grid']['recent_form'].pop()
    assert not lab.load(archive(tmp_path,bad))
    assert 'lineup' in lab.status.text() and lab.season_table.rowCount()==0

def test_disk_failure_cannot_unlock(workspace,tmp_path):
    lab=workspace.replay_lab
    assert lab.load(archive(tmp_path))
    f=workspace.state_dir/'replay-lab'
    f.parent.mkdir(exist_ok=True)
    f.write_text('block directory')
    lab.lock_forecast()
    assert not lab.reveal.isEnabled() and lab.actual.rowCount()==0
    assert 'Results remain hidden' in lab.status.text()

@pytest.mark.skipif(not os.getenv('F1_TEST_DATA'),reason='Requires pinned historical archive')
def test_real_abu_dhabi_and_all_23_races(workspace):
    lab=workspace.replay_lab
    p=Path(os.environ['F1_TEST_DATA'])/'F1_Prediction_Engine/outputs/stage-benchmark-2023-2026.json'
    before=p.read_bytes()
    assert lab.load(p)
    assert 'Abu Dhabi' in lab.event.currentText() and lab.forecasts.rowCount()==22
    assert lab.actual.rowCount()==0
    lab.lock_forecast(); assert lab.actual.rowCount()==0
    lab.reveal_result()
    assert 'Max Verstappen' in lab.result_text.text() and lab.actual.rowCount()==22
    lab.tabs.setCurrentWidget(lab.season_view)
    lab.score_season()
    assert '23 matched races' in lab.season_text.text()
    assert lab.rounds.rowCount()==23 and lab.rounds.item(0,0).text()=='Australia'
    assert lab.rounds.item(22,0).text()=='Abu Dhabi'
    values={lab.season_table.item(i,0).text():[lab.season_table.item(i,j).text() for j in (1,2,3,4)] for i in range(2)}
    assert values=={'Existing engine':['23','9/23','1.833','3.531'],
                    'Grid only':['23','15/23','1.953','3.566']}
    lab.stage.setCurrentIndex(lab.stage.findData('pre_grid'))
    assert lab.season_table.rowCount()==0
    lab.score_season()
    values={lab.season_table.item(i,0).text():lab.season_table.item(i,2).text() for i in range(2)}
    assert values=={'Existing engine':'6/23','Recent form':'7/23'}
    assert p.read_bytes()==before


def test_changed_receipt_cannot_reveal(workspace,tmp_path):
    lab=workspace.replay_lab
    assert lab.load(archive(tmp_path))
    lab.lock_forecast()
    lab.receipt.write_text('{}')
    lab.reveal_result()
    assert lab.actual.rowCount()==0 and 'no longer matches' in lab.status.text()
