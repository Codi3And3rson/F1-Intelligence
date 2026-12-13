"""Chat surface for the existing desktop workspace."""
from html import escape

from PySide6.QtCore import Qt, QTimer, QSize
from PySide6.QtGui import QColor, QPainter, QPainterPath, QKeySequence, QShortcut, QPixmap, QIcon, QPen
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QPushButton, QScrollArea, QSizePolicy, QTextBrowser,
                               QVBoxLayout, QWidget)

from app.components.ask import AskPanel
from app.core.state import atomic_json, read_json
from app.services import records
from app.services.ask_context import OPT_IN, plan

STYLE = """
QWidget {background:#191a1e; color:#f3f2ef; font:15px "Segoe UI"; border:none;}
#side, #side QLabel, #side QListWidget {background:#131418;}
#side {border-right:1px solid #303137;}
#side QListWidget {padding:0;}
QListWidget::item {padding:12px 5px;border-radius:7px;}
QListWidget::item:selected, QListWidget::item:hover {background:#292a30;}
QPushButton {background:#24252b;border:1px solid #3b3c43; border-radius:10px;
             padding:11px 14px;text-align:left;font-weight:500;}
QPushButton:hover {background:#303137;border-color:#65666d;}
QPushButton:focus, QListWidget:focus {border:1px solid #fa6669;}
QPushButton:disabled {color:#9699a3;}
#brand {font: bold 17px "Segoe UI";}
#muted {font:13px "Segoe UI";color:#a8aab4;}
#section {font:bold 11px "Segoe UI"; color:#9799a4;letter-spacing:1.4px;}
#heading {font:600 32px "Segoe UI";letter-spacing:-1px;}
#chip {color:#cdced5;background:#222328;border:1px solid #33343a;
       border-radius:15px;padding:6px 13px;font-size:13px;}
#flat {color:#cecfd6;background:transparent;border:none;padding:9px;font-size:14px;}
#flat:hover,#flat:focus {background:#303137;}
#action {background:#d83840;color:white;border:none;font-weight:bold;text-align:center;}
#action:hover,#action:focus {background:#f14d53;}
#demo {color:#ff898b; background:transparent; border:none; font-weight:600;}
#demo:focus,#demo:hover {background:#342329;}
#new {background:#292a30;font-weight:600;}
#starter {padding:21px 14px;background:#212227;text-align:center;border-color:#38393f;}
#starter:hover,#starter:focus {background:#2d2e34;border-color:#ee6468;}
#input {background:#25262c;border:1px solid #484951;border-radius:18px;}
QLineEdit {background:transparent;font-size:16px;padding:11px;border:1px solid transparent;}
#bubble {background:#2e2f36;border-radius:15px;padding:13px 18px;}
#answer {font:17px "Segoe UI";}
#type {font:bold 13px "Segoe UI";color:#ff777b;}
#verdict {font:600 26px "Segoe UI";}
#link {padding:7px 12px;font-size:13px;color:#dedfe5;}
#drawer {border-left:1px solid #38393f;}
QTextBrowser {font:14px "Segoe UI";color:#d1d2db;padding:0;}
QScrollBar:vertical {width:7px;background:transparent;}
QScrollBar::handle:vertical {background:#505158;border-radius:3px;}
"""


def prompt_icon(title):
    canvas = QPixmap(48, 48)
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(2, 2)
    painter.setPen(QPen(QColor('#ff797b'), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if title == 'Explore history':
        painter.drawEllipse(3, 3, 18, 18)
        painter.drawLine(12, 7, 12, 12)
        painter.drawLine(12, 12, 16, 14)
    elif title == 'Check a claim':
        painter.drawEllipse(2, 2, 15, 15)
        painter.drawLine(15, 15, 21, 21)
        painter.drawLine(6, 10, 9, 13)
        painter.drawLine(9, 13, 13, 7)
    else:
        painter.drawLine(2, 18, 9, 11)
        painter.drawLine(9, 11, 13, 15)
        painter.drawLine(13, 15, 21, 6)
        painter.drawLine(15, 6, 21, 6)
        painter.drawLine(21, 6, 21, 12)
    painter.end()
    return QIcon(canvas)


def label(text, role=''):
    w = QLabel()
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(role)
    w.setText(text)
    w.setWordWrap(role in ('heading', 'answer', 'bubble'))
    return w


def button(text, callback, role=''):
    w = QPushButton(text)
    w.setObjectName(role)
    w.setCursor(Qt.PointingHandCursor)
    w.clicked.connect(lambda: callback())
    return w


class Mark(QWidget):
    def __init__(self, small=False):
        super().__init__()
        self.setFixedSize(31 if small else 62, 20 if small else 40)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(self.width()/62, self.height()/40)
        for x, length in [(0, 11), (16, 11), (32, 14)]:
            path = QPainterPath()
            path.moveTo(x, 36)
            path.lineTo(x+16, 4)
            path.lineTo(x+16+length, 4)
            path.lineTo(x+length, 36)
            path.closeSubpath()
            p.fillPath(path, QColor('#f04b50'))


class Home(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet(STYLE)
        if host.ask_panel is None:
            host.ask_panel = AskPanel(host)
            host.ask_panel.hide()
        self.panel = host.ask_panel
        self.panel.home_mode = True
        self.panel.completed.connect(self.finished)
        self.path = host.state_dir/'local-chats.json'
        try:
            self.chats = read_json(self.path)['chats'][:25]
        except (ValueError, OSError, KeyError, TypeError):
            self.chats = []
        self.current = None
        self.preview = host.predictions.comparison
        self.saved_view = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        side = self.sidebar = QFrame()
        side.setObjectName('side')
        side.setFixedWidth(242)
        layout.addWidget(side)
        left = QVBoxLayout(side)
        left.setContentsMargins(16, 24, 16, 19)
        left.setSpacing(15)
        brand = QHBoxLayout()
        brand.addWidget(Mark(True))
        brand.addWidget(label('F1 Intelligence', 'brand'), 1)
        left.addLayout(brand)
        left.addSpacing(12)
        self.new = button('＋   New chat', self.reset, 'new')
        left.addWidget(self.new)
        left.addSpacing(9)
        left.addWidget(label('RECENT CHATS', 'section'))
        self.recent = QListWidget()
        self.recent.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.recent.setAccessibleName('Recent chats')
        self.recent.itemClicked.connect(self.restore)
        self.recent.itemActivated.connect(self.restore)
        left.addWidget(self.recent, 1)
        self.empty = label('Chats stay on this device.', 'muted')
        left.insertWidget(5, self.empty)
        self.advanced = button('Open Advanced Workspace', host.show_advanced, 'flat')
        left.addWidget(self.advanced)
        main = QVBoxLayout()
        main.setContentsMargins(24, 17, 24, 20)
        layout.addLayout(main, 1)
        header = QHBoxLayout()
        header.addWidget(label('Ask F1', 'brand'))
        self.chip = label('', 'chip')
        header.addSpacing(8)
        header.addWidget(self.chip)
        header.addStretch()
        self.toggle = button('Sources && Details   ◫', self.toggle_drawer, 'flat')
        header.addWidget(self.toggle)
        main.addLayout(header)
        column = QWidget()
        column.setMaximumWidth(820)
        column.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        center = QVBoxLayout(column)
        center.setContentsMargins(6, 8, 6, 0)
        center.setSpacing(15)
        track = QHBoxLayout()
        track.addStretch(1)
        track.addWidget(column, 1000)
        track.addStretch(1)
        main.addLayout(track, 1)
        self.intro = QWidget()
        intro = QVBoxLayout(self.intro)
        intro.setContentsMargins(0, 0, 0, 0)
        intro.setSpacing(20)
        intro.addStretch(3)
        intro.addWidget(Mark(), 0, Qt.AlignHCenter)
        title = label('Explore an F1 race', 'heading')
        title.setAlignment(Qt.AlignCenter)
        intro.addWidget(title)
        sub = label('Look up starting grids and results, check a race claim, or compare a forecast with what actually happened.', 'muted')
        sub.setAlignment(Qt.AlignCenter)
        sub.setWordWrap(True)
        intro.addWidget(sub)
        prompts = QHBoxLayout()
        self.starters = []
        for title, example in [('Explore history', 'Who won Silverstone in 2025?'),
                               ('Check a claim', records.DEMO),
                               ('Forecast a race', 'Who wins the first race of the 2027 season?')]:
            b = button(title, lambda q=example: self.prefill(q), 'starter')
            b.setIcon(prompt_icon(title))
            b.setIconSize(QSize(21, 21))
            b.setToolTip(example)
            self.starters.append(b)
            prompts.addWidget(b, 1)
        prompts.setSpacing(12)
        intro.addLayout(prompts)
        self.demo = button('▷   Try a demo', self.try_demo, 'demo')
        intro.addWidget(self.demo, 0, Qt.AlignCenter)
        intro.addStretch(2)
        center.addWidget(self.intro, 1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        center.addWidget(self.scroll, 1)
        self.actions = QHBoxLayout()
        self.actions.addStretch()
        self.next = button('', lambda: self.submit(self.next.text()))
        self.use = button('Quick Estimate', lambda: self.submit('Use what we have now.'))
        self.compare = button('Compare with actual', self.open_comparison, 'action')
        for b in (self.use, self.next, self.compare):
            self.actions.addWidget(b)
        center.addLayout(self.actions)
        box = QFrame()
        box.setObjectName('input')
        composer = QHBoxLayout(box)
        composer.setContentsMargins(10, 9, 10, 9)
        self.question = QLineEdit()
        self.question.setMaxLength(300)
        self.question.setAccessibleName('Ask F1')
        self.question.setStyleSheet('QLineEdit:focus {border:none;}')
        self.question.setPlaceholderText('Ask about a race…')
        self.send = button('Send   ↑', lambda: self.submit(self.question.text()), 'action')
        self.question.returnPressed.connect(self.send.click)
        self.question.textChanged.connect(self.controls)
        composer.addWidget(self.question, 1)
        composer.addWidget(self.send)
        center.addWidget(box)
        self.note = label('Local records   ·   F1DB  v2026.23.0   ·   CC BY 4.0', 'muted')
        center.addWidget(self.note, 0, Qt.AlignHCenter)
        self.drawer = QFrame()
        self.drawer.setObjectName('drawer')
        self.drawer.setFixedWidth(300)
        details = QVBoxLayout(self.drawer)
        details.setContentsMargins(18, 22, 18, 22)
        details.addWidget(label('Sources & Details', 'brand'))
        self.evidence = QTextBrowser()
        self.evidence.setOpenExternalLinks(True)
        details.addWidget(self.evidence)
        layout.addWidget(self.drawer)
        self.drawer.hide()
        QShortcut(QKeySequence('Ctrl+Shift+N'), self, self.reset)
        QShortcut(QKeySequence('Ctrl+L'), self, self.question.setFocus)
        QShortcut(QKeySequence('Escape'), self, self.close_drawer)
        self.reset()

    def prefill(self, text):
        self.question.setText(text)
        self.question.setFocus()
        self.question.selectAll()

    def try_demo(self):
        if self.panel.worker:
            return
        state, answer = records.lookup(self.host.settings, records.DEMO, {})
        if 'event' not in state:
            state, answer = records.preview_demo()
        self.prompt = records.DEMO
        self.add(state, answer)

    def reset(self):
        if self.panel.worker:
            return
        self.current = dict(state={}, turns=[])
        self.refresh()

    def restore(self, item):
        index = self.recent.row(item)
        if index < 0 or self.panel.worker:
            return
        self.current = self.chats[index]
        self.refresh()

    def refresh(self):
        self.panel.state = self.current['state']
        self.note.setText('Local records   ·   F1DB  v2026.23.0   ·   CC BY 4.0')
        self.question.clear()
        self.recent.clear()
        for chat in self.chats:
            question = chat['turns'][0]['question']
            self.recent.addItem(self.recent.fontMetrics().elidedText(question, Qt.ElideRight, 183))
            self.recent.item(self.recent.count()-1).setToolTip(question)
        self.empty.setVisible(not self.chats)
        if self.current in self.chats:
            self.recent.setCurrentRow(self.chats.index(self.current))
        turns = self.current['turns']
        self.intro.setVisible(not turns)
        self.scroll.setVisible(bool(turns))
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(6, 22, 14, 12)
        layout.setSpacing(14)
        for turn in turns:
            q = label(turn['question'], 'bubble')
            q.setWordWrap(False)
            if q.fontMetrics().horizontalAdvance(turn['question']) > 450:
                q.setWordWrap(True)
                q.setMinimumWidth(380)
                q.setMaximumWidth(515)
            layout.addWidget(q, 0, Qt.AlignRight)
            layout.addWidget(label(turn['kind'], 'type'))
            if 'verdict' in turn:
                layout.addWidget(label(turn['verdict'], 'verdict'))
            answer = label(turn['text'], 'answer')
            answer.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
            layout.addWidget(answer)
            if turn.get('table'):
                table = QLabel()
                table.setTextFormat(Qt.RichText)
                html = '<table cellspacing="0" cellpadding="9" width="100%">'
                for i, row in enumerate(turn['table']):
                    color = '#a7a9b5' if not i else '#efeff2'
                    html += '<tr>'+''.join(f'<td bgcolor="#24252b"><font color="{color}">{escape(c)}</font></td>' for c in row)+'</tr>'
                table.setText(html+'</table>')
                layout.addWidget(table)
            if turn.get('sources'):
                links = QHBoxLayout()
                for source, detail in turn['sources'].items():
                    links.addWidget(button(source+'  ↗', lambda s=source, d=detail: self.show_source(s, d), 'link'))
                links.addStretch()
                layout.addLayout(links)
            layout.addSpacing(12)
        layout.addStretch()
        self.scroll.setWidget(body)
        self.close_drawer()
        self.evidence.clear()
        self.controls()
        self.question.setFocus()
        bar = self.scroll.verticalScrollBar()
        QTimer.singleShot(0, lambda: bar.setValue(bar.maximum()))

    def show_source(self, title, detail):
        lines = [f'<h3>{escape(title)}</h3>']
        for line in detail.splitlines():
            if line.startswith('https://'):
                lines.append(f'<a style="color:#ff888b" href="{escape(line)}">Open original source ↗</a>')
            else:
                lines.append(escape(line))
        self.evidence.setHtml('<br>'.join(lines))
        self.sidebar.setVisible(self.width() >= 1160)
        self.drawer.show()

    def close_drawer(self):
        self.drawer.hide()
        self.sidebar.show()

    def toggle_drawer(self):
        if self.drawer.isVisible():
            self.close_drawer()
            return
        turns = self.current['turns']
        sources = turns[-1].get('sources', {}) if turns else {}
        self.show_source('Evidence', '\n\n'.join(sources.values()) or 'Record links appear here when you ask a question.')

    def controls(self):
        state = self.current['state']
        event = state.get('event', {})
        parts = [str(state.get('season') or 'Any season'), event.get('name', 'Any race'), state.get('session', 'Race')]
        self.chip.setText('  ·  '.join(parts))
        self.chip.setToolTip('  ·  '.join(parts))
        busy = self.panel.worker is not None
        for widget in (self.new, self.recent, self.question, self.send, self.intro):
            widget.setEnabled(not busy)
        self.send.setText('Asking…' if busy else 'Send   ↑')
        last = self.current['turns'][-1] if self.current['turns'] else {}
        free = not busy and not self.question.text().strip()
        self.use.setVisible(bool(free and state.get('offer')))
        self.use.setText('Quick Estimate · '+event.get('name', ''))
        next_text = state.get('next') or (records.FOLLOW if last.get('question') == records.DEMO and last.get('kind') != 'Sample demo' else '')
        self.next.setText(next_text)
        self.next.setVisible(bool(free and next_text))
        self.compare.setVisible(bool(free and last.get('compare')))

    def submit(self, question):
        question = question.strip()
        if not question or self.panel.worker:
            return
        self.prompt = question
        state = self.current['state']
        text = (state.get('pending_detail', '')+' '+question).strip()
        if not (OPT_IN.fullmatch(text) or plan(text, state)):
            lookup = records.lookup(self.host.settings, text, state)
            if lookup:
                context, reply = lookup
                if 'pending' in context:
                    context['pending_detail'] = context.pop('pending')
                self.add(context, reply)
                return
        if OPT_IN.fullmatch(text) and not state.get('offer'):
            self.add(state, records.result('Forecast', 'No Quick Estimate is pending for this race.'))
            return
        if (state.get('season') or 2027) <= 2026:
            self.panel.state = {}
        self.panel.submit(text)
        if self.panel.worker:
            self.current['state'] = self.panel.state
        self.controls()

    def finished(self, message):
        state = self.panel.state
        kind = 'Quick Estimate' if state.get('estimate') else 'Saved forecast' if message.startswith('Saved pre-weekend') else 'Forecast'
        if state.get('offer'):
            message = message.replace('Choose “Estimate ', 'Choose “Quick Estimate · ')
        self.add(state, records.result(kind, message))

    def add(self, state, answer):
        chat = self.current
        self.chats = [c for c in self.chats if c is not chat]
        chat['state'] = state
        chat['turns'].append(dict(answer, question=self.prompt))
        self.chats.insert(0, chat)
        del self.chats[25:]
        self.refresh()
        try:
            atomic_json(self.path, dict(chats=self.chats))
        except OSError:
            self.note.setText('Chat could not be saved locally.')

    def open_comparison(self):
        try:
            report = records.lookup(self.host.settings, records.FOLLOW, self.current['state'],
                                    self.current['turns'][-1]['compare'])
        except ValueError:
            self.note.setText('Replay unavailable or changed. Check the source again.')
            return
        page = self.host.predictions
        self.saved_view = (self.preview.report, self.preview.history, page.details.text(),
                           page.report_tabs.currentIndex(), not page.editor.isHidden(), report)
        self.preview.history = None
        self.preview.set_report(report)
        page.details.setText('Retrospective replay · Roster only · '+report['request']['date'])
        self.host.show_advanced()
        self.host.open_page('Prediction Centre')
        page.set_editor_visible(False)
        page.report_tabs.setCurrentWidget(self.preview)
        page.report_tabs.currentChanged.connect(self.restore_comparison)

    def restore_comparison(self, index=None):
        if not self.saved_view:
            return
        page = self.host.predictions
        page.report_tabs.currentChanged.disconnect(self.restore_comparison)
        previous, history, title, tab, editor, replay = self.saved_view
        self.saved_view = None
        if self.preview.report is replay:
            self.preview.history = history
            self.preview.set_report(previous)
            page.details.setText(title)
            if index is None:
                page.report_tabs.setCurrentIndex(tab)
                page.set_editor_visible(editor)
