import json
import uuid
import os

from app.services.local_server import LocalServer

from PySide6.QtCore import QProcess, QTimer, Signal
from PySide6.QtWidgets import QWidget, QVBoxLayout, QPlainTextEdit, QLineEdit, QPushButton, QHBoxLayout, QLabel

from app.services.ask_context import OPT_IN, intent, plan
from app.core.state import ROOT, atomic_json


class AskPanel(QWidget):
    completed = Signal(str)
    home_mode = False

    def __init__(self, window):
        super().__init__(window)
        self.host = window
        self.server = LocalServer()
        self.state = {}
        self.worker = None
        self.setMinimumWidth(330)
        layout = QVBoxLayout(self)
        self.active = QLabel()
        self.active.setWordWrap(True)
        layout.addWidget(self.active)
        self.transcript = QPlainTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setPlaceholderText('Ask about a race, then try “What about the podium?”')
        self.transcript.document().setMaximumBlockCount(300)
        layout.addWidget(self.transcript)
        self.use = QPushButton()
        self.use.clicked.connect(lambda: self.submit('Use what we have now.'))
        layout.addWidget(self.use)
        self.advance = QPushButton()
        self.advance.clicked.connect(lambda: self.submit(self.advance.text()))
        layout.addWidget(self.advance)
        row = QHBoxLayout()
        self.question = QLineEdit()
        self.question.setMaxLength(300)
        self.question.setPlaceholderText('Ask about a race or podium…')
        self.question.textChanged.connect(self.refresh)
        self.send = QPushButton('Ask')
        self.send.clicked.connect(lambda: self.submit(self.question.text()))
        self.question.returnPressed.connect(self.send.click)
        row.addWidget(self.question)
        row.addWidget(self.send)
        layout.addLayout(row)
        self.refresh()

    def refresh(self):
        event = self.state.get('event')
        season = self.state.get('season')
        metric = self.state.get('metric', 'winner').title()
        race = f"{event['name']} · Round {event['round']}" if event else 'No race selected'
        self.active.setText(f"{race} · {season or 'Season unknown'} · {metric}")
        offer = event and self.state.get('offer') and not self.question.text().strip()
        label = self.state.get('next')
        self.advance.setVisible(bool(label))
        self.advance.setText(label or '')
        self.advance.setEnabled(bool(label) and self.worker is None and not self.question.text().strip())
        self.use.setText(f"Estimate {event['name']}" if offer else 'Estimate')
        self.use.setEnabled(bool(offer) and self.worker is None)

    def submit(self, text):
        if self.worker or not text.strip():
            return
        text = text.strip()
        prior = self.state
        selection, follow = intent(text, prior)
        if not (follow or OPT_IN.fullmatch(text)):
            # Drop the event, cached probabilities and consent before any I/O.
            previous = prior.get('event')
            leg = plan(text, prior)
            if leg:
                selection['metric'] = 'podium' if leg == 'second' else 'winner'
            prior = dict(selection)
            if leg == 'second':
                prior['next'] = self.state['next']
            elif leg == 'opener' and self.state.get('await_year'):
                prior['await_year'] = True
            if previous and previous['year'] == selection['season']:
                prior['previous_round'] = previous['round']
            self.state = selection
            self.refresh()
        engine = self.host.engine
        try:
            exe = engine.interpreter()
            if os.getenv('F1_ASK_SERVER') and not (
                    plan(text, prior) == 'opener' and not selection['season']):
                self.server.start()
        except OSError as exc:
            self.transcript.appendPlainText(str(exc))
            self.completed.emit(str(exc))
            return
        self.transcript.appendPlainText('You · ' + text.strip())
        self.question.clear()
        self.set_busy(True)
        process = self.worker = QProcess(self)
        process.finished.connect(self.finish)
        process.errorOccurred.connect(self.failed)
        timeout = QTimer(process)
        timeout.setSingleShot(True)
        timeout.timeout.connect(process.kill)
        timeout.start(155000 if 'F1_ASK_SERVER' in os.environ else 110000)
        process.start(exe, ['-I', '-B', str(ROOT / 'app/services/ask.py')])
        process.write(json.dumps(dict(question=text, prior=prior, engine=str(engine.root),
                                      offline=self.home_mode and not os.getenv('F1_ASK_PORT'),
                                      root=engine.settings['data_root'])).encode())
        process.closeWriteChannel()

    def set_busy(self, busy):
        for control in (self.question, self.send):
            control.setEnabled(not busy)
        self.send.setText('Asking…' if busy else 'Ask')
        self.refresh()
        if busy:
            self.use.setEnabled(False)

    def failed(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.finish(-1)

    def finish(self, code):
        worker, self.worker = self.worker, None
        worker.deleteLater()
        message = 'Ask worker failed or timed out. Check the engine environment.'
        try:
            if code:
                raise ValueError
            reply = json.loads(bytes(worker.readAllStandardOutput()))
            if 'error' in reply:
                message = reply['error']
                self.transcript.appendPlainText(reply['error'] + '\n')
                return
            message = reply['text']
            self.state = reply['state']
            self.transcript.appendPlainText(reply['text'] + '\n')
            if reply.get('store'):
                path = self.host.state_dir / 'quick-estimates' / (uuid.uuid4().hex + '.json')
                atomic_json(path, self.state['estimate'])
        except OSError:
            message += '\nCould not save this estimate locally.'
            self.transcript.appendPlainText(message)
        except (ValueError, KeyError):
            self.transcript.appendPlainText('Ask worker failed or timed out. Check the engine environment.')
        finally:
            self.set_busy(False)
            self.question.setFocus()
            self.completed.emit(message)

    def stop(self):
        if self.worker:
            worker = self.worker
            worker.kill()
            worker.waitForFinished(2000)
        self.server.stop()
