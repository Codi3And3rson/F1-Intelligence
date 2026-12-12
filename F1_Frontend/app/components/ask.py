import json
import uuid

from PySide6.QtCore import QProcess, QTimer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QPlainTextEdit, QLineEdit, QPushButton, QHBoxLayout

from app.core.state import ROOT, atomic_json


class AskPanel(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.host = window
        self.pending = self.worker = None
        self.setMinimumWidth(330)
        layout = QVBoxLayout(self)
        self.transcript = QPlainTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setPlaceholderText('Ask who wins the first race of a season.')
        self.transcript.document().setMaximumBlockCount(300)
        layout.addWidget(self.transcript)
        self.use = QPushButton('Use what we have')
        self.use.hide()
        self.use.clicked.connect(lambda: self.submit('Use what we have now.'))
        layout.addWidget(self.use)
        row = QHBoxLayout()
        self.question = QLineEdit()
        self.question.setMaxLength(300)
        self.question.setPlaceholderText('Ask about a season opener…')
        self.send = QPushButton('Ask')
        self.send.clicked.connect(lambda: self.submit(self.question.text()))
        self.question.returnPressed.connect(self.send.click)
        row.addWidget(self.question)
        row.addWidget(self.send)
        layout.addLayout(row)

    def submit(self, text):
        if self.worker or not text.strip():
            return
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
        process.write(json.dumps(dict(question=text, prior=self.pending, engine=str(engine.root),
                                      root=engine.settings['data_root'])).encode())
        process.closeWriteChannel()

    def set_busy(self, busy):
        for control in (self.question, self.send, self.use):
            control.setEnabled(not busy)
        self.send.setText('Asking…' if busy else 'Ask')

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
            self.pending = reply.get('pending')
            self.use.setVisible(bool(self.pending))
            self.transcript.appendPlainText(reply['text'] + '\n')
            if 'estimate' in reply:
                path = self.host.state_dir / 'quick-estimates' / (uuid.uuid4().hex + '.json')
                atomic_json(path, reply['estimate'])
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
