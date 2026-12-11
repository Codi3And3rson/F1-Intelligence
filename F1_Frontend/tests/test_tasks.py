"""Exercise real asynchronous child processes without depending on acquired data."""
import json
import os
import sys
from types import SimpleNamespace

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import pytest

pytest.importorskip('PySide6')
pytest.importorskip('pytestqt')
from PySide6.QtCore import QProcess, QTimer
from PySide6.QtWidgets import QMessageBox

from app.core.state import atomic_json, normalize, project_payload
from app.core.window import MainWindow


INSPECTION = {
    'kind': 'inspect', 'races': 10, 'usable': 8, 'latest': '2025-12-01',
    'source': {'attribution': 'Synthetic test fixture'},
}


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda parent, title, text: warnings.append((title, text)))
    w = MainWindow(normalize({'confirmations': False, 'unsaved_warning': False}), tmp_path)
    qtbot.addWidget(w)
    w.test_warnings = warnings
    yield w
    if w.process is not None:
        w.cancel_task()
        qtbot.waitUntil(lambda: w.process is None, timeout=5000)
    w.dirty = False


def script_engine(window, tmp_path, script):
    path = tmp_path / 'worker.py'
    path.write_text(script, encoding='utf-8')
    window.engine = SimpleNamespace(command=lambda *args: (sys.executable, [str(path)], str(tmp_path)))


def test_async_success_keeps_event_loop_responsive(window, qtbot, tmp_path):
    script_engine(window, tmp_path, 'import time\ntime.sleep(0.2)\nprint(' + repr(json.dumps(INSPECTION)) + ')\n')
    ticks = []
    timer = QTimer(window)
    timer.timeout.connect(lambda: ticks.append(True))
    timer.start(10)
    window.start_task('inspect')
    qtbot.waitUntil(lambda: window.process is None, timeout=10000)
    timer.stop()
    assert ticks
    assert '10 races' in window.overview.status.text()
    assert 'Completed inspect' in window.log.toPlainText()
    assert window.task_label.text() == 'Idle'
    assert not window.test_warnings


@pytest.mark.parametrize('failure', ['missing_executable', 'nonzero_exit', 'invalid_json'])
def test_task_failure_allows_next_task(window, qtbot, tmp_path, failure):
    if failure == 'missing_executable':
        window.engine = SimpleNamespace(command=lambda *args: (str(tmp_path / 'missing.exe'), [], str(tmp_path)))
    elif failure == 'nonzero_exit':
        script_engine(window, tmp_path, "import sys\nprint('controlled failure', file=sys.stderr)\nsys.exit(7)\n")
    else:
        script_engine(window, tmp_path, "print('invalid json')\n")
    window.start_task('inspect')
    qtbot.waitUntil(lambda: window.process is None, timeout=10000)
    assert window.job is None
    assert window.task_label.text() == 'Idle'
    assert len(window.test_warnings) == 1
    assert window.overview.status.text() == 'Not inspected'
    if failure == 'nonzero_exit':
        assert 'controlled failure' in window.log.toPlainText()
    script_engine(window, tmp_path, 'print(' + repr(json.dumps(INSPECTION)) + ')\n')
    window.start_task('inspect')
    qtbot.waitUntil(lambda: window.process is None, timeout=10000)
    assert '10 races' in window.overview.status.text()
    assert len(window.test_warnings) == 1


def test_cancel_ignores_output_and_allows_restart(window, qtbot, tmp_path):
    marker = tmp_path / 'ready'
    script_engine(window, tmp_path,
                  'import pathlib, time\nprint(' + repr(json.dumps(INSPECTION)) + ', flush=True)\n'
                  + 'pathlib.Path(' + repr(str(marker)) + ").write_text('ready')\ntime.sleep(30)\n")
    window.start_task('inspect')
    qtbot.waitUntil(marker.exists, timeout=10000)
    first_process = window.process
    window.start_task('inspect')
    assert window.process is first_process
    window.cancel_task()
    qtbot.waitUntil(lambda: window.process is None, timeout=10000)
    assert window.overview.status.text() == 'Not inspected'
    assert 'partial results ignored' in window.log.toPlainText()
    assert not window.test_warnings
    script_engine(window, tmp_path, 'print(' + repr(json.dumps(INSPECTION)) + ')\n')
    window.start_task('inspect')
    # A queued callback from an old process must not finish the new task.
    window.finish_task(0, QProcess.ExitStatus.NormalExit, first_process)
    assert window.process is not None
    qtbot.waitUntil(lambda: window.process is None, timeout=10000)
    assert '10 races' in window.overview.status.text()


def test_active_job_blocks_project_recovery_and_engine_changes(window, qtbot, tmp_path):
    original = window.predictions.request(False)
    recovery = project_payload({'date': '2025-12-01', 'stage': 'roster', 'entries': []},
                               'Prediction Centre', ['Prediction Centre'])
    atomic_json(tmp_path / 'recovery.json', recovery)
    script_engine(window, tmp_path, 'import time\ntime.sleep(30)\n')
    window.start_task('inspect')
    window.recover()
    assert window.predictions.request(False) == original
    assert window.project is None
    assert 'Cancel or finish' in window.statusBar().currentMessage()
    with pytest.raises(ValueError, match='active task'):
        window.apply_project(recovery)
    with pytest.raises(ValueError, match='active task'):
        window.apply_settings({**window.settings, 'data_root': str(tmp_path)})
    assert not (tmp_path / 'settings.json').exists()
    # Appearance changes are independent of the pending task's data.
    window.apply_settings({**window.settings, 'theme': 'Light'})
    assert window.settings['theme'] == 'Light'
    window.cancel_task()
    qtbot.waitUntil(lambda: window.process is None, timeout=10000)
    window.recover()
    assert window.predictions.date.text() == '2025-12-01'
    assert window.dirty


@pytest.mark.parametrize('tabs,active', [(['Prediction Centre'], 'Prediction Centre'), ([], '')])
def test_previous_session_restores_exact_tabs(qtbot, tmp_path, tabs, active):
    project = tmp_path / 'saved.f1project'
    atomic_json(project, project_payload({'date': '', 'stage': 'grid', 'entries': []},
                                        'Command Centre', ['Command Centre', 'Data Registry']))
    atomic_json(tmp_path / 'session.json', {'project': str(project), 'tabs': tabs, 'active': active})
    w = MainWindow(normalize({'startup_behavior': 'Previous session'}), tmp_path)
    qtbot.addWidget(w)
    assert [w.tabs.tabText(i) for i in range(w.tabs.count())] == tabs
    assert w.project == project
    w.dirty = False


@pytest.mark.parametrize('session', [[], None, {'recent': None, 'tabs': None, 'project': 12},
                                     {'recent': [12, 'valid'], 'tabs': [{}, 'Command Centre'], 'active': {}}])
def test_malformed_session_does_not_break_startup(qtbot, tmp_path, session):
    atomic_json(tmp_path / 'session.json', session)
    w = MainWindow(normalize({'startup_behavior': 'Previous session'}), tmp_path)
    qtbot.addWidget(w)
    assert all(isinstance(p, str) for p in w.recent)
    w.dirty = False
