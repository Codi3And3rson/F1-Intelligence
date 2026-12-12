"""Seat assignments are historical context only. Links open on explicit user action."""
from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QTableWidgetItem, QVBoxLayout, QWidget

from app.components.widgets import button, label, table


def date_label(stamp):
    if not stamp:
        return 'Undated'
    if len(stamp)==10:
        return stamp + ' · date only'
    return stamp.replace('T',' ').replace('Z',' UTC')


def outcome(row, incoming):
    actual = row['actual']
    if actual['session']=='FP1':
        return incoming + ' · FP1' if actual['appeared'] else 'FP1 · Not available'
    if actual['started'] is None:
        return 'Start · Not available'
    if not actual['started']:
        return incoming + ' · Did not start'
    status = actual['status']
    return incoming + ' · Started' + ((' · P' if status.isdigit() else ' · ') + status if status else '')


class SeatTimeline(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        self.rows = []
        self.grid = table(['Event', 'Constructor', 'Announced', 'Scope', 'Actually drove · F1DB', 'Published'])
        self.grid.setAccessibleName('Seat Change Timeline')
        self.grid.verticalHeader().hide()
        self.grid.setWordWrap(False)
        header = self.grid.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setStretchLastSection(True)
        header.setSectionResizeMode(QHeaderView.Interactive)
        layout.addWidget(self.grid, 1)
        self.detail = label('')
        layout.addWidget(self.detail)
        actions = QHBoxLayout()
        self.source = button('Open announcement', lambda:self.open_source(False))
        self.recap = button('Open team recap', lambda:self.open_source(True))
        actions.addWidget(self.source)
        actions.addWidget(self.recap)
        actions.addWidget(label('Select a row for its source. Announcements do not establish a full roster.'),1)
        layout.addLayout(actions)
        self.grid.currentCellChanged.connect(self.describe)

    def populate(self, card, names):
        self.grid.setRowCount(0)
        self.rows = card.get('announced_substitutions') or []
        self.grid.setRowCount(len(self.rows))
        for i, row in enumerate(self.rows):
            incoming = names[row['incoming_driver_id']]
            outgoing = names.get(row['outgoing_driver_id'])
            change = (outgoing + ' → ' if outgoing else '') + incoming
            if not row['verified']:
                change = 'Unverified · ' + change
            elif not row['published']:
                change = 'Undated · ' + change
            cells = (f"R{row['round']} · {row['event']}",row['constructor_id'].replace('-', ' ').title(),
                     change, row['scope'], outcome(row,incoming), date_label(row['published']))
            for j, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setToolTip(text + ' · ' + date_label(row['published']))
                self.grid.setItem(i,j,item)
        metrics = self.grid.fontMetrics()
        for col in range(self.grid.columnCount()):
            values = [self.grid.horizontalHeaderItem(col).text()]
            values.extend(self.grid.item(i,col).text() for i in range(len(self.rows)))
            self.grid.setColumnWidth(col, max(map(metrics.horizontalAdvance,values)) + 32)
        if self.rows:
            self.grid.setCurrentCell(len(self.rows)-1,0)
        self.describe()

    def describe(self, *_):
        i = self.grid.currentRow()
        row = self.rows[i] if 0 <= i < len(self.rows) else None
        self.source.setEnabled(bool(row and row['source_url']))
        self.recap.setVisible(bool(row and row.get('recap')))
        if not row:
            self.detail.setText('No seat notices in this export for the selected driver.')
            return
        publisher = ('Formula 1' if 'formula1.com/' in (row['source_url'] or '')
                     else 'Haas' if row['source_url'] else 'Source unavailable')
        stamp = date_label(row['published'])
        text = f"{publisher} · {stamp}   /   {row['role']}   /   Event {row['race_id']}"
        if not row['verified']:
            text += ' · Unverified'
        if row.get('supersedes'):
            text += ' · Supersedes ' + row['supersedes'] + ' · ' + date_label(row.get('revision_published'))
        if row.get('note'):
            text += '\n' + row['note']
        if row.get('recap'):
            recap = row['recap']
            text += f"\nTeam recap · {recap['published']}   {recap['fact']}"
        self.detail.setText(text)

    def open_source(self, recap):
        i = self.grid.currentRow()
        if i >= 0:
            row = self.rows[i]
            QDesktopServices.openUrl(QUrl((row['recap'] if recap else row)['source_url']))
