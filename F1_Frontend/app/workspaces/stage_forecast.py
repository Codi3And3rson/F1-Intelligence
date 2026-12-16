"""Separate local 2027 predictions with no changes to default reports or settings."""
import json
from pathlib import Path

from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QHBoxLayout, QVBoxLayout

from app.components.widgets import button, label, table
from app.services.engine import Engine
from app.workspaces.fp1_comparison import STAGES, populate


class StageForecast(QDialog):
    def __init__(self, parent, settings):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle('Prediction Centre  /  Optional stages')
        self.resize(880, 680)
        self.settings = settings.copy()
        self.base = Path(settings['project_location'])/'2027 Pre-grid Prospective'
        layout = QVBoxLayout(self)
        layout.addWidget(label('2027  /  Optional forecast', 'heading'))
        layout.addWidget(label('Requires a verified pre-weekend entry and a local stage manifest. '
                               'The default forecast and official log stay unchanged.', 'muted'))
        self.mode = QComboBox()
        self.mode.addItem('Select a stage…', None)
        for key, name in STAGES:
            self.mode.addItem(name, key)
        layout.addWidget(self.mode)
        self.status = label('')
        layout.addWidget(self.status)
        self.grid = table([])
        layout.addWidget(self.grid, 1)
        actions = QHBoxLayout()
        self.run = button('Choose manifest and run…', self.choose)
        self.save = button('Save local report…', self.export)
        actions.addWidget(self.run)
        actions.addWidget(self.save)
        actions.addStretch()
        actions.addWidget(button('Close', self.reject))
        layout.addLayout(actions)
        self.worker = QProcess(self)
        self.worker.finished.connect(self.done_run)
        self.worker.errorOccurred.connect(self.failed)
        self.finished.connect(self.stop)
        self.mode.currentIndexChanged.connect(self.reset)
        self.reset()

    def reset(self, *_):
        self.report = None
        self.save.setEnabled(False)
        self.run.setEnabled(bool(self.mode.currentData()))
        self.grid.setRowCount(0)
        self.status.setText('FP1 falls back to recent form. Later stages retain their own verified inputs.')

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Local stage manifest', str(self.base), 'JSON (*.json)')
        if not path:
            return
        self.reset()
        try:
            exe = Engine(self.settings).interpreter()
        except FileNotFoundError as exc:
            self.status.setText(str(exc))
            return
        self.status.setText('Checking entry, timestamps and source revisions…')
        self.mode.setEnabled(False)
        self.run.setEnabled(False)
        self.worker.setWorkingDirectory(str(Path(__file__).resolve().parents[3]/'F1_Prediction_Engine'))
        self.worker.start(exe, ['-B', '-m', 'f1engine.stages', '--log', str(self.base/'log'),
                                '--mode', self.mode.currentData(), '--manifest', path])

    def stop(self, *_):
        if self.worker.state() != QProcess.ProcessState.NotRunning:
            self.worker.kill()
            self.worker.waitForFinished(2000)

    def failed(self, *_):
        self.mode.setEnabled(True)
        self.reset()
        self.status.setText('Forecast blocked. Check Engine Python and verified inputs.')

    def done_run(self, code, *_):
        raw = bytes(self.worker.readAllStandardOutput())
        error = bytes(self.worker.readAllStandardError()).decode(errors='replace').strip()
        self.mode.setEnabled(True)
        self.run.setEnabled(True)
        if code:
            self.failed()
            if error:
                self.status.setText('Forecast blocked · ' + error.splitlines()[-1])
            return
        try:
            data = json.loads(raw)
            rows = [[r['driver'], r['team'], round(100*r['win'], 2), round(100*r['podium'], 2),
                     round(r['expected_position'], 2)] for r in data['results']]
            if not rows or data['mode'] != self.mode.currentData():
                raise ValueError
            populate(self.grid, ['Driver', 'Team', 'Win %', 'Podium %', 'Expected position'],
                     sorted(rows, key=lambda row: row[-1]))
            note = data.get('reason', 'Applied')
            self.status.setText(f"{data['event']['name']}  ·  FP1 {data['practice']}  ·  {note}  ·  "
                                f"Trained through {data['training_through']}")
        except (ValueError, KeyError, TypeError):
            self.failed()
            return
        self.report = data
        self.save.setEnabled(True)

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, 'New private report', str(self.base.parent),
                                               'JSON (*.json)')
        if not path:
            return
        try:
            target = Path(path).resolve()
            if target.is_relative_to((self.base/'log').resolve()):
                raise ValueError('Keep forecasts outside the official log')
            with target.open('x', encoding='utf-8') as stream:
                json.dump(self.report, stream, indent=2, allow_nan=False)
            self.status.setText('Saved · ' + str(target))
        except (OSError, ValueError) as exc:
            self.status.setText(str(exc))
