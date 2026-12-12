import json
import uuid

from PySide6.QtCore import QProcess, QTimer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QPlainTextEdit, QLineEdit, QPushButton, QHBoxLayout, QLabel

from app.services.ask_context import OPT_IN, intent
from app.core.state import ROOT, atomic_json


class AskPanel(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.host = window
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
            prior = dict(selection)
            if previous and previous['year'] == selection['season']:
                prior['previous_round'] = previous['round']
            self.state = selection
            self.refresh()
        engine = self.host.engine
        try:
            exe = engine.interpreter()
        except FileNotFoundError as exc:
            self.transcript.appendPlainText(str(exc))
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
        timeout.start(110000)
        process.start(exe, ['-I', '-B', str(ROOT / 'app/services/ask.py')])
        process.write(json.dumps(dict(question=text, prior=prior, engine=str(engine.root),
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
        try:
            if code:
                raise ValueError
            reply = json.loads(bytes(worker.readAllStandardOutput()))
            if 'error' in reply:
                self.transcript.appendPlainText(reply['error'] + '\n')
                return
            self.state = reply['state']
            self.transcript.appendPlainText(reply['text'] + '\n')
            if reply.get('store'):
                path = self.host.state_dir / 'quick-estimates' / (uuid.uuid4().hex + '.json')
                atomic_json(path, self.state['estimate'])
        except OSError:
            self.transcript.appendPlainText('Could not save this estimate locally.')
        except (ValueError, KeyError):
            self.transcript.appendPlainText('Ask worker failed or timed out. Check the engine environment.')
        finally:
            self.set_busy(False)
            self.question.setFocus()

    def stop(self):
        if self.worker:
            worker = self.worker
            worker.kill()
            worker.waitForFinished(2000)
