"""Historical 2026 reference, isolated from project and forecast state."""
from PySide6.QtWidgets import (
    QComboBox, QGroupBox, QHBoxLayout, QStackedWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from app.components.widgets import button, label, table
from app.services.driver_form import VERSION, load_form

NA = 'Not available'


def team(key):
    return 'McLaren' if key == 'mclaren' else key.replace('-', ' ').title()


def assignments(events):
    spans = []
    for event in events:
        number, key = event['round'], event['constructor_id']
        if spans and spans[-1][0] == key and spans[-1][2] + 1 == number:
            spans[-1][2] = number
        else:
            spans.append([key, number, number])
    return '   →   '.join(f'{team(key)}  R{first}' + (f'–{last}' if first != last else '')
                          for key, first, last in spans)


def display_rows(widget, rows):
    widget.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            widget.setItem(i, j, QTableWidgetItem(str(value) if value is not None else NA))
    widget.verticalHeader().hide()
    widget.setWordWrap(False)
    widget.resizeColumnsToContents()
    for column in range(widget.columnCount() - 1):
        widget.setColumnWidth(column, widget.columnWidth(column) + 12)


def weekend(event, names):
    grid = 'Pit lane' if event['grid_status'] == 'pit_lane' else event['numbered_grid']
    gain = event['positions_gained']
    ahead = event['qualifying_ahead']
    disposition = event['disposition']
    retirement = {'no_retirement_recorded': 'None recorded', 'non_start': 'Did not start',
                  'unresolved_status': NA}.get(disposition, disposition.replace('_', ' ').capitalize())
    if event['retirement_reason']:
        retirement += ' · ' + event['retirement_reason']
    teammate = event['qualifying_teammate']
    return (f"R{event['round']}", team(event['constructor_id']), grid, event['status'],
            f'{gain:+d}' if gain else gain, names.get(teammate, teammate),
            ('Ahead' if ahead else 'Behind') if ahead is not None else NA, retirement)


class DriverForm(QWidget):
    def __init__(self, path):
        super().__init__()
        self.path = path
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        layout.addLayout(header)
        header.addWidget(label('Historical form · 2026', 'subheading'))
        self.counts = label('')
        header.addSpacing(18)
        header.addWidget(self.counts, 1)
        header.addWidget(button('Reload', self.reload))
        self.section = QComboBox()
        self.section.addItems(['Race drivers', 'Practice only'])
        self.section.setAccessibleName('Driver group')
        self.driver = QComboBox()
        self.driver.setAccessibleName('Race driver')
        controls = QHBoxLayout()
        layout.addLayout(controls)
        controls.addWidget(self.section)
        controls.addWidget(self.driver, 1)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        race = QWidget()
        self.pages.addWidget(race)
        body = QVBoxLayout(race)
        body.setContentsMargins(0, 0, 0, 0)
        self.teams = label('', 'subheading')
        body.addWidget(self.teams)
        metrics = QHBoxLayout()
        body.addLayout(metrics)
        self.values = []
        for title in ('Race starts', 'Qualifying vs teammate', 'Median qualifying gap', 'Median gain from grid'):
            box = QGroupBox(title)
            column = QVBoxLayout(box)
            value, detail = label('', 'subheading'), label('')
            column.addWidget(value)
            column.addWidget(detail)
            self.values.append((value, detail))
            metrics.addWidget(box, 1)
        self.recent = label('')
        body.addWidget(self.recent)
        self.events = table(['Round', 'Constructor', 'Grid', 'Finish', 'Gain', 'Qualifying teammate',
                             'Duel', 'Retirement label'])
        body.addWidget(self.events, 1)
        body.addWidget(label('Positive gap means faster. Gains exclude pit lane, missing grids and retirements. '
                             'Retirement labels do not establish fault.'))
        self.practice = table(['Practice-only driver', 'Constructor · practice weekends'])
        self.pages.addWidget(self.practice)
        layout.addWidget(label(f'F1DB {VERSION} · CC BY 4.0   /   Historical results only · Not a confirmed 2027 roster'))
        self.section.currentIndexChanged.connect(self.select_section)
        self.driver.currentIndexChanged.connect(self.select_driver)

    def showEvent(self, event):
        super().showEvent(event)
        self.reload()

    def reload(self):
        selected = self.driver.currentData()
        self.driver.clear()
        self.cards = {}
        try:
            cards, practice = load_form(self.path())
        except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
            self.counts.setText(f'{NA} · Choose a valid 2026 driver-cards.json for F1DB {VERSION} in System Configuration.')
            self.section.hide()
            self.driver.hide()
            self.pages.hide()
            return
        self.cards = {c['driver_id']: c for c in cards}
        self.names = {key: c['name'] for key, c in self.cards.items()}
        self.counts.setText(f"{len(cards)} race drivers   ·   {sum(c['starts'] for c in cards)} starts   ·   "
                            f"{len(practice)} practice-only drivers")
        display_rows(self.practice, [
            (rows[0]['name'], '    /    '.join(f"{team(r['constructor_id'])} · {r['practice_weekends']}"
                                               for r in rows)) for rows in practice.values()])
        for key, name in self.names.items():
            self.driver.addItem(name, key)
        self.driver.setCurrentIndex(max(0, self.driver.findData(selected)))
        self.section.show()
        self.pages.show()
        self.select_section(self.section.currentIndex())

    def select_section(self, index):
        self.pages.setCurrentIndex(index)
        self.driver.setVisible(index == 0)

    def select_driver(self, index):
        if index < 0:
            return
        card = self.cards[self.driver.itemData(index)]
        events = card['events']
        self.teams.setText(assignments(events))
        decisions = card['qualifying_decisions']
        gap = card['qualifying_median_faster_pct']
        gain = card['median_positions_gained']
        ahead = card['qualifying_ahead']
        stats = [
            (str(card['starts']), f'{len(events)} race entries' if len(events) != 1 else '1 race entry'),
            (f'{ahead}–{decisions - ahead}' if decisions else NA, f'Ahead–behind · n = {decisions}'),
            (f'{gap:+.3f}%' if gap is not None else NA, f"Timed pairs · n = {card['qualifying_timed_pairs']}"),
            (f'{gain:+g}' if gain is not None else NA, f"Numbered grids · n = {card['numbered_gain_samples']}"),
        ]
        for (value, detail), (text, sample) in zip(self.values, stats):
            value.setText(text)
            detail.setText(sample)
        finishes = [f"P{e['classified_position']}" if e['classified_position'] else e['status']
                    for e in reversed(events[-8:])]
        self.recent.setText('Recent results, latest first     ' + '   ·   '.join(finishes))
        display_rows(self.events, [weekend(event, self.names) for event in reversed(events)])
        self.events.scrollToTop()
