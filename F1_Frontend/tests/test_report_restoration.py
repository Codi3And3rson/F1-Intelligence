"""Completed reports survive project moves and session restarts without an engine."""
import os
from copy import deepcopy

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import pytest
pytest.importorskip('PySide6')
pytest.importorskip('pytestqt')
from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QFileDialog, QMessageBox
from app.core.state import atomic_json, read_json, normalize, project_payload
from app.core.window import MainWindow
from test_report_store import forecast, backtest


@pytest.fixture
def make_window(qtbot, tmp_path):
    created = []
    def make(profile='profile', initial=None, **settings):
        w = MainWindow(normalize({'unsaved_warning': False, **settings}), tmp_path / profile, initial)
        qtbot.addWidget(w)
        created.append(w)
        return w
    yield make
    for w in created:
        w.dirty = False


def saved_project(reports=None):
    return project_payload(forecast()['request'], 'Prediction Centre',
                           ['Command Centre', 'Prediction Centre'], reports)


def test_project_roundtrip_is_portable_and_exports_exact_report(make_window, tmp_path, monkeypatch):
    reports = {'forecast': forecast(), 'backtest': backtest()}
    reports['backtest'].update(from_year=2022, to_year=2023, stage='roster')
    w = make_window()
    w.apply_project(saved_project(reports))
    original_paths = list(w.reports.values())
    path = tmp_path / 'portable.f1project'
    w.project = path
    assert w.save_project()
    for original in original_paths:
        original.unlink()
    restored = make_window('elsewhere', path)
    assert restored.predictions.distribution.rowCount() == 3
    assert restored.lab.results.rowCount() == 1
    assert (restored.lab.start.value(),restored.lab.end.value(),restored.lab.stage.currentText()) == (2022,2023,'roster')
    assert read_json(restored.reports['forecast']) == reports['forecast']
    assert read_json(restored.reports['backtest']) == reports['backtest']
    assert 'Restored forecast, backtest' in restored.statusBar().currentMessage()
    assert not restored.dirty
    exported = tmp_path / 'export.json'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(exported), ''))
    restored.export_report('forecast')
    assert read_json(exported) == reports['forecast']


def test_previous_session_restores_latest_reports_and_closed_tabs(make_window, tmp_path):
    old = forecast()
    latest = deepcopy(old)
    latest['samples'] = 1024
    path = tmp_path / 'project.f1project'
    atomic_json(path, saved_project({'forecast': old}))
    w = make_window(initial=path)
    w.restore_saved_reports({'forecast': latest, 'backtest': backtest()})
    while w.tabs.count():
        w.close_tab(0)
    w.save_session()
    for p in w.reports.values():
        p.unlink()
    restored = make_window(startup_behavior='Previous session')
    assert restored.tabs.count() == 0
    assert read_json(restored.reports['forecast'])['samples'] == 1024
    assert restored.dirty  # The newer snapshot still needs saving into the project.
    assert restored.lab.results.rowCount() == 1
    assert read_json(path)['reports']['forecast']['samples'] == 512


@pytest.mark.parametrize('settings', [{'startup_behavior': 'Home'}, {'startup_behavior': 'Blank workspace'},
                                      {'startup_behavior': 'Previous session', 'restore_session': False}])
def test_report_restoration_respects_startup_settings(make_window, tmp_path, settings):
    atomic_json(tmp_path / 'profile/session.json', {'reports': {'forecast': forecast()}})
    w = make_window(**settings)
    assert not w.reports
    assert w.predictions.results.rowCount() == 0


def test_explicit_project_ignores_unrelated_session_reports(make_window, tmp_path):
    atomic_json(tmp_path / 'profile/session.json', {'reports': {'forecast': forecast()}})
    other = tmp_path / 'other.f1project'
    atomic_json(other, saved_project({'backtest': backtest()}))
    w = make_window(initial=other, startup_behavior='Previous session')
    assert set(w.reports) == {'backtest'}
    w.new_project()
    assert not w.reports
    assert w.lab.results.rowCount() == 0


def test_corrupt_report_preserves_valid_sibling_and_surfaces_warning(make_window, tmp_path):
    path = tmp_path / 'damaged.f1project'
    atomic_json(path, saved_project({'forecast': {'kind': 'forecast'}, 'backtest': backtest()}))
    w = make_window(initial=path)
    assert set(w.reports) == {'backtest'}
    assert w.predictions.results.rowCount() == 0
    assert 'could not be restored' in w.statusBar().currentMessage()
    assert 'forecast' in w.log.toPlainText()


@pytest.mark.parametrize('overlay', [None, {'forecast': {'kind': 'forecast'}}, 'bad'])
def test_corrupt_session_preserves_intact_project_report(make_window, tmp_path, overlay):
    path = tmp_path / 'intact.f1project'
    atomic_json(path, saved_project({'forecast': forecast()}))
    atomic_json(tmp_path / 'profile/session.json', {'project': str(path), 'reports': overlay})
    w = make_window(startup_behavior='Previous session')
    assert read_json(w.reports['forecast']) == forecast()
    assert 'could not be restored' in w.statusBar().currentMessage()


def test_legacy_project_and_session_are_compatible(make_window, tmp_path):
    path = tmp_path / 'legacy.f1project'
    atomic_json(path, saved_project())
    atomic_json(tmp_path / 'profile/session.json', {'project': str(path)})
    w = make_window(startup_behavior='Previous session')
    assert w.predictions.request() == forecast()['request']
    assert not w.reports
    w.apply_project(saved_project({'forecast': forecast()}))
    assert w.save_project()
    restored = make_window(startup_behavior='Previous session')
    assert 'forecast' in restored.reports  # Missing legacy overlay keeps project reports.


def test_unnamed_session_restores_only_valid_request(make_window, tmp_path):
    report = forecast()
    atomic_json(tmp_path / 'profile/session.json', {'reports': {'forecast': report}})
    w = make_window(startup_behavior='Previous session')
    assert w.project is None
    assert w.predictions.request() == report['request']
    assert w.dirty  # An unnamed restored report can be saved as a portable project.
    report['request'] = {'entries': None}
    atomic_json(tmp_path / 'other/session.json', {'reports': {'forecast': report}})
    other = make_window('other', startup_behavior='Previous session')
    assert other.predictions.date.text() == ''
    assert other.predictions.results.rowCount() == 3
    assert 'request not restored' in other.log.toPlainText()


def test_discarded_reports_are_not_resurrected(make_window, tmp_path, monkeypatch):
    path = tmp_path / 'saved.f1project'
    atomic_json(path, saved_project({'forecast': forecast()}))
    w = make_window(initial=path, unsaved_warning=True)
    latest = forecast(); latest['samples'] = 1024
    w.restore_saved_reports({'forecast': latest})
    w.mark_dirty()
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.StandardButton.Discard)
    assert w.ask_discard()
    w.save_session()
    assert 'reports' not in read_json(tmp_path / 'profile/session.json')
    restored = make_window(startup_behavior='Previous session')
    assert read_json(restored.reports['forecast'])['samples'] == 512
    assert not restored.dirty


def test_failed_save_keeps_existing_project_and_dirty_state(make_window, tmp_path, monkeypatch):
    path = tmp_path / 'saved.f1project'
    atomic_json(path, saved_project())
    before = path.read_bytes()
    w = make_window(initial=path)
    w.restore_saved_reports({'forecast': forecast()})
    w.mark_dirty()
    w.reports['forecast'].unlink()
    warnings = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: warnings.append(args[-1]))
    assert not w.save_project()
    assert w.dirty
    assert path.read_bytes() == before
    assert 'Cannot save completed forecast' in warnings[0]


def test_completed_report_marks_project_dirty(make_window, tmp_path):
    w = make_window()
    path = tmp_path / 'run/report.json'
    atomic_json(path, forecast())
    w.process = QProcess(w)
    w.job = ('forecast', path, path.parent, 0)
    w.stdout = bytearray(); w.stderr = bytearray()
    w.finish_task(0, QProcess.ExitStatus.NormalExit)
    assert w.dirty
    assert w.reports['forecast'] == path


def test_recovery_snapshot_includes_completed_reports(make_window, tmp_path):
    w = make_window()
    w.apply_project(saved_project({'forecast': forecast(), 'backtest': backtest()}))
    w.mark_dirty()
    w.save_recovery()
    w.new_project()
    w.recover()
    assert set(w.reports) == {'forecast', 'backtest'}
    assert w.dirty
