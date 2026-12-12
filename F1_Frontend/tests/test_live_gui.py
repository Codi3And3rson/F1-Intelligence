"""Opt-in real QProcess workflow; same source paths as test_live_engine.py."""
import json
import os
import subprocess
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
pytest.importorskip('pytestqt')
from PySide6.QtWidgets import QFileDialog, QMessageBox
from app.core.state import normalize, read_json
from app.core.window import MainWindow
from app.services.engine import parse_report


@pytest.mark.skipif(not (os.getenv('F1_TEST_DATA') and os.getenv('F1_TEST_ENGINE')),
                    reason='Provide local data and standalone engine paths')
def test_real_desktop_workflow(qtbot, tmp_path, monkeypatch):
    settings = normalize(dict(data_root=os.environ['F1_TEST_DATA'],
                              engine_root=os.environ['F1_TEST_ENGINE'],
                              engine_python=os.getenv('F1_TEST_PYTHON', ''),
                              confirmations=False, unsaved_warning=False, samples=512))
    w = MainWindow(settings, tmp_path)
    qtbot.addWidget(w)
    warnings = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: warnings.append(str(args[-1])))

    def run(kind):
        w.start_task(kind)
        qtbot.waitUntil(lambda: w.process is None, timeout=120000)
        assert not warnings, warnings
        assert f'Completed {kind}' in w.log.toPlainText()

    run('inspect')
    assert 'Verified source' in w.overview.status.text()
    run('history')
    history = w.pages['Historical Explorer']
    # Exercise sorted pagination before selecting the event for the full workflow.
    from PySide6.QtCore import Qt
    history.results.sortByColumn(0, Qt.SortOrder.DescendingOrder)
    history.last_page.click()
    assert history.model.offset + history.model.rowCount() == len(history.data['races'])
    history.results.sortByColumn(3, Qt.SortOrder.AscendingOrder)
    history.year.setCurrentText('2026')
    history.results.selectRow(history.results.model().rowCount() - 1)
    selected_race = history.model.row_values(history.results.currentIndex().row())
    metadata = history.data['event_metadata']
    assert not metadata['diagnostics'], metadata['diagnostics']
    assert sum(event['tyre_nomination'] is not None for event in metadata['events'].values()) == 23
    assert sum(bool(event['sessions']) for event in metadata['events'].values()) == 196
    nomination = metadata['events'][str(selected_race[0])]['tyre_nomination']
    assert nomination['hard'] in history.event_details.compounds.text()
    assert nomination['published_at_utc'] in history.event_details.tyre_details.toPlainText()
    assert history.event_details.session_table.rowCount() > 0
    assert history.event_details.availability_table.rowCount() == len(metadata['availability'])
    assert history.create_forecast.isEnabled()
    history.create_forecast.click()
    request = w.predictions.request()
    run('forecast')
    report = parse_report(read_json(w.reports['forecast']), 'forecast')
    assert report['training_through'] < request['date']
    assert w.predictions.distribution.rowCount() == len(request['entries'])
    assert w.predictions.distribution.columnCount() == len(request['entries'])
    assert w.predictions.editor.isHidden()
    assert w.predictions.report_tabs.currentIndex() == 0
    assert w.predictions.chart_rows.count() == len(request['entries']) + 1
    w.predictions.raw_button.click()
    assert json.loads(w.predictions.raw_source.toPlainText()) == report['source']

    # The desktop must display the same deterministic output as the standalone CLI.
    standalone = tmp_path / 'standalone.json'
    request_path = w.reports['forecast'].parent / 'request.json'
    exe, args, cwd = w.engine.command('forecast', standalone, request_path)
    subprocess.run([exe, *args], cwd=cwd, capture_output=True, text=True, check=True, timeout=120)
    assert read_json(standalone)['results'] == report['results']

    exported = tmp_path / 'exported.json'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(exported), 'JSON (*.json)'))
    w.export_report('forecast')
    assert read_json(exported) == report
    w.lab.start.setValue(2025)
    w.lab.end.setValue(2025)
    run('backtest')
    backtest = read_json(w.reports['backtest'])
    assert backtest['evaluated'] > 0
    assert w.lab.results.rowCount() == len(backtest['summary'])
    # Saved reports must survive a fresh profile without rerunning the engine.
    project_path = tmp_path / 'saved.f1project'
    w.project = project_path
    assert w.save_project()
    saved_paths = list(w.reports.values())
    w.save_session()
    for path in saved_paths:
        path.unlink()
    restored = MainWindow(settings, tmp_path / 'fresh-profile', project_path)
    qtbot.addWidget(restored)
    assert read_json(restored.reports['forecast']) == report
    assert read_json(restored.reports['backtest']) == backtest
    assert restored.predictions.distribution.rowCount() == len(request['entries'])
    assert restored.lab.results.rowCount() == len(backtest['summary'])
    restored.export_report('forecast')
    assert read_json(exported) == report
    # Session snapshots retain the same full payloads, independent of deleted runs.
    previous = MainWindow({**settings, 'startup_behavior': 'Previous session'}, tmp_path)
    qtbot.addWidget(previous)
    assert read_json(previous.reports['forecast']) == report
    assert read_json(previous.reports['backtest']) == backtest
    w.dirty = False
