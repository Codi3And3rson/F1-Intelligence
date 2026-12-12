"""Historical 2026 reference, isolated from project and forecast state."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QGroupBox, QHeaderView, QHBoxLayout, QStackedWidget, QTableWidget, QTabWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from app.components.widgets import button, label, table
from app.components.seat_timeline import SeatTimeline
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
    if widget.horizontalHeader().sectionResizeMode(0) != QHeaderView.Interactive:
        return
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


def span(row):
    first, last = row['first_round'], row['last_round']
    return f'R{first}' if first == last else f'R{first}–{last}'


def duel(sample):
    ahead, n = sample['value'], sample['n']
    return f'{ahead}–{n-ahead}   (n = {n})' if ahead is not None else NA


def measured(sample, fmt, unit=''):
    value = sample['value']
    return f"{value:{fmt}}{unit}   (n = {sample['n']})" if value is not None else NA


def practice_text(row):
    rounds = ', '.join(f"R{e['round']}" for e in row.get('events', []))
    return f"{team(row['constructor_id'])} · {row['practice_weekends']}" + (f'   ({rounds})' if rounds else '')


class ContextTabs(QTabWidget):
    def __init__(self, weekends):
        super().__init__()
        self.form = table(['Window', 'Starts', 'Classified', 'Median finish', 'Points / start', 'Retired', 'Non-starts'])
        self.duels = table(['Constructor','Teammate','Qualifying W–L','Median gap','Race W–L'])
        self.runs = label('')
        self.add_page('Recent form', [self.form, self.runs, label('Season comparisons by teammate', 'subheading'),
            self.duels, label('Race points only. Non-starts count within each span. Positive qualifying gap means faster.')])
        self.stints = table(['Rounds','Constructor','Race starts'])
        self.lineups = table(['Rounds','Constructor','Race entries'])
        self.latest = label('', 'subheading')
        self.practice = label('')
        seats = QWidget()
        columns = QHBoxLayout(seats)
        columns.setContentsMargins(0, 0, 0, 0)
        for title, view, size in [('Driver stints', self.stints, 2), ('Constructor lineups', self.lineups, 3)]:
            column = QVBoxLayout()
            column.addWidget(label(title, 'subheading'))
            column.addWidget(view, 1)
            columns.addLayout(column, size)
        self.seat_views = QTabWidget()
        self.timeline = SeatTimeline()
        self.seat_views.addTab(self.timeline, 'Seat Change Timeline')
        self.seat_views.addTab(seats, 'Stints and lineups')
        self.add_page('Teams and seats', [self.latest, self.seat_views, self.practice])
        self.reliability = table(['Window','Starts','Retired','Mechanical','Incident','Unknown cause','Unresolved status'])
        self.reasons = table(['Round','Constructor','Result','Category','Source label'])
        self.add_page('Reliability', [self.reliability, label('Retirements and unresolved results', 'subheading'),
            self.reasons, label('A classified result can include a retirement. Unresolved statuses and non-starts '
                                'are excluded from retirement counts. Labels do not establish fault.')])
        for view in (self.form,self.duels,self.stints,self.lineups,self.reliability,self.reasons):
            header = view.horizontalHeader()
            header.setStretchLastSection(False)
            header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            header.setSectionResizeMode(QHeaderView.Stretch)
            header.setMinimumSectionSize(105)
        for column in (0,1):
            self.lineups.horizontalHeader().setSectionResizeMode(column,QHeaderView.ResizeToContents)
        self.add_page('Weekends', [weekends, label('Gains exclude pit lane, missing grids and retirements. '
                                                 'Positive qualifying gap means faster.')])

    def add_page(self, name, widgets):
        page = QWidget()
        layout = QVBoxLayout(page)
        for w in widgets:
            layout.addWidget(w, 1 if isinstance(w,(QTableWidget,QTabWidget)) else 0)
        self.addTab(page, name)

    def populate(self, card, names):
        available = 'windows' in card
        for i in range(3):
            self.setTabVisible(i, available)
        if not available:
            self.setCurrentIndex(3)
            return
        recent, reliability, results = [], [], []
        for title,key in [('Last 5','last_5'),('Last 10','last_10'),('Season','season')]:
            w = card['windows'][key]
            starts = w['starts']['n']
            recent.append((title,starts,w['classified']['n'],measured(w['median_finish'],'g'),
                           measured(w['points_per_start'],'.2f'),w['retirements']['n'],w['non_starts']['n']))
            reliability.append((title,starts,*(w[k]['n'] for k in ('retirements','mechanical_label','incident_label',
                                                                   'other_or_unknown_retirement','unresolved_status'))))
            if key != 'season':
                finishes = [f"P{e['classified_position']}" if e['classified_position'] else e['status']
                            for e in reversed(card['events']) if e['race_id'] in w['starts']['race_ids']]
                results.append(title + '    ' + ('  ·  '.join(finishes) or NA))
        self.runs.setText('Latest first     ' + '       /       '.join(results))
        display_rows(self.form, recent)
        display_rows(self.reliability, reliability)
        display_rows(self.duels, [(team(r['constructor_id']),names.get(r['teammate_id'],r['teammate_id']),
                                  duel(r['qualifying']),measured(r['gap'],'+.3f','%'),duel(r['race']))
                                 for r in card['comparisons']])
        last = card['assignments'][-1]
        self.latest.setText(f"Latest 2026 team · {team(last['constructor_id'])}     "
                            f"Season starts with team · {card['samples']['latest_team']['n']}     "
                            f"Latest stint · {last['starts']}")
        display_rows(self.stints, [(span(s),team(s['constructor_id']),s['starts']) for s in card['assignments']])
        display_rows(self.lineups, [(span(s),team(s['constructor_id']),'  /  '.join(names.get(d,d) for d in s['drivers']))
                                    for s in card['lineups']])
        practice = '    ·    '.join(f"R{r['round']} {team(r['constructor_id'])}" for r in card['practice_only_events'])
        self.timeline.populate(card,names)
        self.seat_views.setCurrentIndex(0 if self.timeline.rows else 1)
        self.practice.setText('F1DB practice without a race entry    ' + (practice or 'None recorded'))
        categories = {'mechanical_label':'Mechanical','incident_label':'Incident',
                      'other_or_unknown_retirement':'Unknown cause','unresolved_status':'Unresolved status'}
        display_rows(self.reasons, [(f"R{e['round']}",team(e['constructor_id']),e['status'],
                                    categories[e['disposition']],e['retirement_reason'])
                                   for e in card['events'] if e['disposition'] in categories])
        for view in (self.form,self.duels,self.stints,self.lineups,self.reliability,self.reasons):
            view.scrollToTop()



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
        self.context = ContextTabs(self.events)
        body.addWidget(self.context, 1)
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
            (rows[0]['name'], '    /    '.join(practice_text(r)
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
        self.recent.setVisible('windows' not in card)
        self.context.populate(card,self.names)
