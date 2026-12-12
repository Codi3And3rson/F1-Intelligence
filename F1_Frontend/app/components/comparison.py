"""Saved forecast versus local race classification."""
import sqlite3
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHeaderView, QHBoxLayout, QVBoxLayout, QWidget
from app.components.widgets import button, fill, label, table
from app.services.comparison import cached_history, compare


class Comparison(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.report = self.history = None
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        self.title = label('No completed forecast loaded.', 'subheading')
        header.addWidget(self.title, 1)
        self.load = button('Load local history', lambda: window.start_task('history'))
        header.addWidget(self.load)
        layout.addLayout(header)
        self.summary = label('')
        layout.addWidget(self.summary)
        self.table = table(['Driver ID', 'Win %', 'Podium %', 'Expected', 'Result', 'Order', 'Abs. error', 'Constructor'])
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(100)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for column, width in [(0, 185), (7, 145)]:
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
            self.table.setColumnWidth(column, width)
        self.table.sortItems(3, Qt.SortOrder.AscendingOrder)
        layout.addWidget(self.table, 1)
        self.note = label('Order uses F1DB classification order, including nonfinishers. '
                          'Absolute error is the distance from the expected position.', 'muted')
        layout.addWidget(self.note)
        self.set_report(None)

    def set_report(self, report):
        self.report = report
        self.table.setRowCount(0)
        self.summary.clear()
        self.title.setText('No completed forecast loaded.' if not report else 'Saved forecast')
        self.note.hide()
        self.load.setEnabled(bool(report))
        if report and self.isVisible():
            self.refresh()

    def set_history(self, history):
        self.history = history
        if self.isVisible():
            self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def refresh(self):
        if not self.report:
            return
        self.table.setRowCount(0)
        self.note.hide()
        try:
            history = self.history or cached_history(self.report, self.window.settings['engine_root'])
            race, inferred, rows = compare(self.report, history)
        except (ValueError, OSError, sqlite3.Error) as error:
            self.title.setText('Comparison unavailable')
            self.summary.setText(str(error))
            return
        source = 'ID resolved by date in verified release' if inferred else 'Saved event ID'
        self.title.setText(f'{race[4].replace("-", " ").title()} · {race[3]} · Event {race[0]}')
        mae = sum(r[-1] for r in rows) / len(rows)
        winner = next(r for r in rows if r[5] == 1)
        self.summary.setText(f'{len(rows)} drivers · Mean absolute error {mae:.2f} places · '
                             f'Winner {winner[0]} ({winner[1]:.2f}% forecast)\n{source} · F1DB local classification')
        teams = {r['driver']: r['team'] for r in self.report['results']}
        fill(self.table, [[round(v, 3) if isinstance(v, float) else v for v in row] + [teams[row[0]]]
                          for row in rows])
        for i in range(len(rows)):
            for j in range(1, 7):
                self.table.item(i, j).setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.note.show()
