"""Opt-in results view. No project, saved lock or forecast settings are changed."""
import json
from pathlib import Path
from statistics import fmean

from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout,
                               QHeaderView, QVBoxLayout)

from app.components.widgets import button, fill, label, table
from app.services.engine import Engine
from app.services.replay_lab import entrant_name, event_title

METHODS = [('engine', 'Current engine'), ('recent', 'Recent form'), ('fp1', 'Recent form + FP1')]


def scorecard(rows):
    result = []
    for key, name in METHODS:
        scores = [r[key]['metrics'] for r in rows]
        hits = sum(s['top_pick_correct'] for s in scores)
        averages = [round(fmean(s[k] for s in scores), 4) for k in
                    ('winner_log_loss', 'winner_brier', 'podium_brier',
                     'ranked_probability_score', 'rank_mae')]
        result.append([name, f'{hits:g}/{len(rows)}', *averages])
    return result


def pick(row, method):
    odds = row[method]['win']
    return ' / '.join(entrant_name(row['drivers'][i]) for i, x in enumerate(odds)
                      if x == max(odds))


def populate(widget, headers, rows):
    widget.setSortingEnabled(False)
    widget.clear()
    widget.setColumnCount(len(headers))
    widget.setHorizontalHeaderLabels(headers)
    widget.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
    fill(widget, rows)
    head = widget.horizontalHeader()
    head.setStretchLastSection(False)
    head.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    metrics = widget.fontMetrics()
    for i, title in enumerate(headers):
        width = max(metrics.horizontalAdvance(str(row[i])) for row in rows) + 24
        widget.setColumnWidth(i, max(width, metrics.horizontalAdvance(title) + 40))
    head.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    if len(headers) == 7:
        for i in range(1, len(headers)):
            widget.setColumnWidth(i, max(widget.columnWidth(i), 112))
    if sum(widget.columnWidth(i) for i in range(1, len(headers))) + 176 > widget.viewport().width():
        head.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        widget.setColumnWidth(0, 176)
        head.setStretchLastSection(True)
    for i in range(1, len(headers)):
        for j in range(len(rows)):
            widget.item(j, i).setTextAlignment(Qt.AlignmentFlag.AlignCenter)


class FP1Comparison(QDialog):
    def __init__(self, parent, settings):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle('Replay Lab  /  2026 FP1 comparison')
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(1130, 760)
        self.settings = settings.copy()
        self.archive = Path(settings['project_location'])/'OpenF1 2026 Import'/'openf1.db'
        self.rows = []
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 16, 20, 16)
        box.setSpacing(10)
        top = QHBoxLayout()
        heading = label('2026  /  FP1 comparison', 'heading')
        heading.setWordWrap(False)
        top.addWidget(heading)
        top.addStretch()
        self.browse = button('Choose local archive…', self.choose)
        top.addWidget(self.browse)
        top.addWidget(button('Close', self.reject))
        box.addLayout(top)
        box.addWidget(label('Experimental  ·  Pre-qualifying replay with the actual field. '
                            'Historical publication times are unverified. The default forecast is unchanged.', 'muted'))
        self.status = label('')
        box.addWidget(self.status)
        self.scope = QComboBox()
        self.scope.setAccessibleName('Season or completed Grand Prix')
        self.scope.currentIndexChanged.connect(self.render)
        box.addWidget(self.scope)
        self.scores = table([])
        self.details = table([])
        for grid in (self.scores, self.details):
            grid.verticalHeader().hide()
            grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.scores.setAccessibleName('Model scorecard')
        self.scores.setFixedHeight(148)
        self.details.setAccessibleName('Comparison with actual classifications')
        self.details.cellDoubleClicked.connect(self.open_race)
        box.addWidget(self.scores)
        box.addWidget(label('Lower errors and probability scores are better. Rank error is in positions. '
                            'RPS measures the whole finishing order. Tied winner picks share credit.', 'muted'))
        self.context = label('', 'subheading')
        box.addWidget(self.context)
        box.addWidget(self.details, 1)
        self.note = label('', 'muted')
        box.addWidget(self.note)
        box.addWidget(label('F1DB v2026.23.0  ·  CC BY 4.0  ·  Derived forecasts  /  Local OpenF1 practice  ·  8,192 draws per race', 'muted'))
        self.worker = QProcess(self)
        self.worker.finished.connect(self.finished_run)
        self.worker.errorOccurred.connect(self.failed)
        self.finished.connect(self.stop)

    def stop(self, *_):
        if self.worker.state() != QProcess.ProcessState.NotRunning:
            self.worker.kill()
            self.worker.waitForFinished(2000)

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Open local practice archive',
                                               str(self.archive.parent), 'SQLite (*.db *.sqlite)')
        if path:
            self.archive = Path(path)
            self.start()

    def start(self):
        self.rows = []
        self.scope.clear()
        self.scope.setEnabled(False)
        self.browse.setEnabled(False)
        self.status.setText('Replaying completed races in order…')
        self.note.clear()
        self.context.clear()
        for grid in (self.scores, self.details):
            grid.setRowCount(0)
        root = Path(__file__).resolve().parents[3]/'F1_Prediction_Engine'
        try:
            exe = Engine(self.settings).interpreter()
        except FileNotFoundError:
            self.failed()
            return
        self.worker.setWorkingDirectory(str(root))
        self.worker.start(exe, ['-B', '-m', 'f1engine.fp1_replay', '--data-root',
                                self.settings['data_root'], '--practice', str(self.archive)])

    def failed(self, *_):
        self.browse.setEnabled(True)
        self.status.setText('Could not run the comparison. Check Engine Python and the verified F1DB v2026.23.0 data root in Settings.')

    def finished_run(self, code, *_):
        raw = bytes(self.worker.readAllStandardOutput())
        self.worker.readAllStandardError()
        if code:
            self.failed()
            return
        try:
            rows = json.loads(raw)
            if not rows:
                raise ValueError
        except ValueError:
            self.failed()
            return
        self.show_rows(rows)

    def show_rows(self, rows):
        self.rows = rows
        n = sum(not r['fallback'] for r in rows)
        self.status.setText(
            f'FP1 applied in {n} of {len(rows)} races  ·  {len(rows)-n} used recent form only.'
            if n else 'No usable FP1 races. Showing recent form only for the optional model. Choose a local OpenF1 archive.')
        self.status.setToolTip(str(self.archive))
        self.scope.blockSignals(True)
        self.scope.clear()
        if n:
            self.scope.addItem(f'Season  ·  {n} races with FP1', 'eligible')
        self.scope.addItem(f'Season  ·  All {len(rows)} races including fallback', 'all')
        for r in rows:
            suffix = '  ·  fallback' if r['fallback'] else ''
            self.scope.addItem(f"{r['date']}   /   {event_title(r['id'])}{suffix}", r['id'])
        self.scope.blockSignals(False)
        self.scope.setEnabled(True)
        self.browse.setEnabled(True)
        self.render()

    def open_race(self, index, _column):
        if self.scope.currentData() in ('eligible', 'all'):
            race = self.details.item(index, 0).data(Qt.ItemDataRole.UserRole)
            self.scope.setCurrentIndex(self.scope.findData(race))

    def render(self, *_):
        key = self.scope.currentData()
        if key is None:
            return
        season = key in ('eligible', 'all')
        selected = [r for r in self.rows if key == 'all' or key == r['id']
                    or (key == 'eligible' and not r['fallback'])]
        scores = scorecard(selected)
        if not any(not row['fallback'] for row in selected):
            scores[-1][0] = 'FP1 off · recent form'
        populate(self.scores, ['Method', 'Picks', 'Win log loss', 'Win Brier', 'Podium Brier',
                               'RPS', 'Rank error'], scores)
        self.scores.setFixedHeight(self.scores.horizontalHeader().height() +
                                   self.scores.verticalHeader().length() + 24)
        if season:
            self.context.setText('Race results  /  Double-click a race for driver predictions')
            rows = []
            for r in selected:
                winner = entrant_name(r['drivers'][r['actual'].index(1)])
                rows.append([event_title(r['id']), 'Fallback' if r['fallback'] else 'Applied',
                             winner, pick(r, 'engine'), pick(r, 'fp1'),
                             *[round(r[k]['metrics']['rank_mae'], 2) for k in ('engine','fp1')]])
            populate(self.details, ['Grand Prix', 'FP1', 'Winner', 'Engine pick', 'Optional pick',
                                    'Engine error', 'Optional error'], rows)
            for i, r in enumerate(selected):
                self.details.item(i, 0).setData(Qt.ItemDataRole.UserRole, r['id'])
            delta = scores[0][-1] - scores[-1][-1]
            direction = 'lower' if delta >= 0 else 'higher'
            self.note.setText(f'Optional rank error is {abs(delta):.2f} positions {direction} than the engine. '
                              'Compare with recent form to isolate FP1. Fallback uses recent form alone.')
        else:
            r = selected[0]
            gate = 'Sprint Qualifying' if r.get('sprint') else 'Qualifying'
            detail = (f"Cutoff {r['cutoff']}  ·  1 hour before {gate}" if r.get('cutoff') else 'No verified cutoff')
            self.context.setText(f"{event_title(r['id'])}  /  {r['covered']} of {len(r['drivers'])} covered  ·  {detail}")
            rows = []
            for i, driver in enumerate(r['drivers']):
                rows.append([entrant_name(driver), r['actual'][i],
                             *[round(r[k]['rank'][i], 2) for k, _ in METHODS],
                             *[round(100*r[k]['win'][i], 2) for k, _ in METHODS],
                             *[round(100*r[k]['podium'][i], 2) for k in ('engine','fp1')]])
            populate(self.details, ['Driver','Actual','Engine','Recent','Optional','Eng win %',
                                    'Recent win %','Opt win %','Eng top 3 %','Opt top 3 %'],
                     sorted(rows, key=lambda x: x[1]))
            reason = f"Fallback to recent form · {r['fallback']}" if r['fallback'] else 'Recent form + FP1'
            self.note.setText(f"{reason}  ·  Trained through {r['through']}. "
                              'Finish predictions are expected positions. Actual uses classification order.')
        self.details.scrollToTop()
