"""Offline fixtures. No model, acquisition files or benchmark runner required."""
from hashlib import sha256
import json
import os
import sys

import pytest

from app.services import ask, ask_form
from app.services.ask_evidence import Unavailable, opener, saved

QUESTION = 'Who wins the first race of the 2027 season?'
FOLLOWUP = 'Use what we have now.'
EVENT = dict(year=2027, name='Example', date='2027-04-04', id=91)
RESOLVE = '{"action":"resolve_event","year":2027}'
QUICK = '{"action":"quick_estimate"}'


def stub(*replies):
    it = iter(replies)
    return lambda *_: next(it)


def write(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(obj), encoding='utf8')
    return sha256(path.read_bytes()).hexdigest()


def calendar(root, races):
    path = root / '2027_calendar_venues_local.json'
    digest = write(path, dict(races=races))
    write(root / 'MANIFESTS/F1-SRC-005.json', [dict(status='VERIFIED', local_path=path.name, sha256=digest)])


def test_ambiguous_catalog(tmp_path):
    race = dict(round=1, event='Example', race_date=EVENT['date'])
    calendar(tmp_path, [dict(race, round=2), race])
    assert opener(tmp_path, 2027)['name'] == 'Example'
    calendar(tmp_path, [race, dict(race, event='Elsewhere')])
    with pytest.raises(Unavailable, match='Ambiguous'):
        ask.answer(QUESTION, None, tmp_path, tmp_path, stub(RESOLVE))


@pytest.mark.parametrize('reply', [
    'broken', 'null', '[]', '{"action":"write_benchmark","year":2027}', QUICK,
    '{"action":"resolve_event","year":2027,"win_probability":0.99}',
    '{"action":"resolve_event","year":2001}', '{"action":"shell","action":"resolve_event","year":2027}',
])
def test_rejected_before_lookup(reply, tmp_path):
    with pytest.raises(Unavailable, match='invalid model'):
        ask.answer(QUESTION, EVENT, tmp_path, tmp_path, stub(reply))
    assert not list(tmp_path.iterdir())


def test_no_implicit_consent():
    for question, prior in [(FOLLOWUP, None), ('Do not use what we have', EVENT),
                            ('Use what we have now. Write the log.', EVENT)]:
        with pytest.raises(Unavailable):
            ask.route(question, prior, stub(QUICK))


def test_unavailable(monkeypatch):
    def offline(*args, **kw):
        raise ConnectionRefusedError
    monkeypatch.setenv('F1_ASK_PORT', '1')
    monkeypatch.setattr(ask, 'HTTPConnection', offline)
    with pytest.raises(Unavailable, match='unavailable'):
        ask.route(QUESTION, None, ask.chat)


@pytest.fixture
def mapped(monkeypatch):
    monkeypatch.setattr(ask, 'opener', lambda *_: dict(EVENT))
    monkeypatch.setattr(ask, 'readiness', lambda *_: (91, ['event roster']))


def seal(path, data):
    digest = sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    write(path, dict(data, digest=digest))
    return digest


def test_saved_forecast_and_invented_explanation(tmp_path, mapped):
    log = tmp_path / 'log'
    code = dict(commit='fixture', sha256={'model.py': 'fixture'})
    methods = ['engine', 'recent_form', 'recent_mean_simulator']
    protocol = dict(kind='prospective_protocol', season=2027, samples=8192, scale=.85956,
                    created_utc='2025-01-01T00:00:00Z', code=code, methods=methods)
    digest = seal(log / 'protocol.json', protocol)
    rows = [dict(driver=d, team='team', win_probability=p, expected_finishing_rank=2)
            for d, p in zip(('a', 'b', 'c'), (.11, .53865, .35135))]
    source = dict(revision='v1', published_at_utc='2025-10-01T00:00:00Z', availability=dict(status='verified'))
    f = dict(kind='prospective_forecast', run_id='test', status='eligible', exclusions=[], protocol_digest=digest,
             event=dict(year=2027, name='Example', event_id=91, fp1_start_utc='2027-04-02T10:00:00Z',
                        race_start_utc='2027-04-04T12:00:00Z'),
             started_at_utc='2025-12-01T00:00:00Z', completed_at_utc='2025-12-01T00:01:00Z',
             cutoff_utc='2027-04-01T10:00:00Z', training_through='2025-09-01', code=code,
             seed=133, samples=8192, scale=.85956, roster=rows, methods=dict.fromkeys(methods, rows),
             inputs=dict.fromkeys(('schedule', 'roster', 'history'), source))
    path = log / 'forecasts/test.json'
    seal(path, f)
    response = ask.answer(QUESTION, None, tmp_path, tmp_path, stub(RESOLVE, '{"choice":"a","pick":"X 99%"}'))
    text = response['text']
    assert f"B ({rows[1]['win_probability']:.2%})" in text and f"C ({rows[2]['win_probability']:.2%})" in text
    assert 'history v1' in text and '99%' not in text and 'rejected' in text and 'pending' not in response
    assert saved(log, dict(EVENT, id=92)) is None
    for change in [dict(status='excluded'), dict(kind='quick_estimate'), dict(protocol_digest='x'),
                   dict(completed_at_utc='2027-04-02T00:00:00Z'), dict(methods={'engine': rows})]:
        seal(path, dict(f, **change))
        assert saved(log, EVENT) is None


def test_incomplete_announcement(tmp_path):
    path = tmp_path / 'TEST_PUBLIC_SOURCE_RESEARCH.md'
    text = '2027 F1 line-ups confirmed in full\n2027 grid is complete and names 4 season seats:\n\n- A: One, Two\n'
    names = dict(a='One', b='Two', c='Three', d='Four')
    path.write_text(text + '- B: Three, Four\n')
    assert len(ask_form.announced(tmp_path, 2027, names)) == 4
    for last in ['', '- B: Three, One\n', '- B: Three, Unknown\n', '- A: Three, Four\n']:
        path.write_text(text + last)
        assert not ask_form.announced(tmp_path, 2027, names)


def test_ranking_without_odds(tmp_path, mapped, monkeypatch):
    initial = ask.answer(QUESTION, None, tmp_path, tmp_path, stub(RESOLVE))
    assert initial['pending'] == EVENT and 'Use what we have' in initial['text']
    def ranking(root, folder, event):
        assert event == EVENT
        return dict(ranking=['Alpha', 'Beta'], through='2025-12-01', revision='test', races=3)
    monkeypatch.setattr(ask, 'quick', ranking)
    reply = ask.answer(FOLLOWUP, initial['pending'], tmp_path, tmp_path, stub(QUICK, '{"choice":"a"}'))
    assert '1. Alpha' in reply['text'] and '%' not in reply['text']
    with pytest.raises(Unavailable, match='changed'):
        ask.answer(FOLLOWUP, dict(EVENT, id=2), tmp_path, tmp_path, stub(QUICK))


def test_dock_optional_and_model_missing(tmp_path, qtbot, monkeypatch):
    from app.core.window import MainWindow
    from app.core.state import normalize
    monkeypatch.delenv('F1_ASK_ENABLED', raising=False)
    settings = normalize(dict(engine_python=sys.executable))
    normal = MainWindow(settings, tmp_path)
    qtbot.addWidget(normal)
    assert normal.ask_panel is None
    monkeypatch.setenv('F1_ASK_ENABLED', '1')
    monkeypatch.setenv('F1_ASK_EVIDENCE', str(tmp_path))
    monkeypatch.delenv('F1_ASK_PORT', raising=False)
    window = MainWindow(settings, tmp_path)
    qtbot.addWidget(window)
    panel = window.ask_panel
    panel.question.setText(QUESTION)
    panel.send.click()
    qtbot.waitUntil(lambda: panel.worker is None, timeout=10000)
    assert 'unavailable' in panel.transcript.toPlainText()
    assert not window.dirty and not window.reports and not (tmp_path / 'quick-estimates').exists()


@pytest.mark.skipif(not all(os.getenv(k) for k in ('F1_TEST_DATA', 'F1_TEST_ENGINE', 'F1_TEST_ASK_EVIDENCE')),
                    reason='Needs reviewed local evidence for a pending season opener')
def test_real_evidence_with_stub_router(tmp_path, qtbot, monkeypatch):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread
    from app.core.window import MainWindow
    from app.core.state import normalize

    replies = iter([RESOLVE, QUICK, '{"choice":"a"}'])

    class Router(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers['Content-Length']))
            self.send_response(200)
            self.end_headers()
            choice = dict(finish_reason='stop', message=dict(content=next(replies)))
            self.wfile.write(json.dumps(dict(choices=[choice])).encode())

    monkeypatch.setenv('F1_ASK_ENABLED', '1')
    monkeypatch.setenv('F1_ASK_EVIDENCE', os.environ['F1_TEST_ASK_EVIDENCE'])
    settings = normalize(dict(engine_root=os.environ['F1_TEST_ENGINE'], data_root=os.environ['F1_TEST_DATA'],
                              engine_python=os.getenv('F1_TEST_PYTHON', '')))
    with HTTPServer(('127.0.0.1', 0), Router) as server:
        monkeypatch.setenv('F1_ASK_PORT', str(server.server_port))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            window = MainWindow(settings, tmp_path)
            qtbot.addWidget(window)
            panel = window.ask_panel
            panel.submit(QUESTION)
            qtbot.waitUntil(lambda: panel.worker is None, timeout=30000)
            event = panel.pending
            assert event and not panel.use.isHidden()
            assert not (tmp_path / 'quick-estimates').exists()
            panel.use.click()
            qtbot.waitUntil(lambda: panel.worker is None, timeout=30000)
            text = panel.transcript.toPlainText()
            assert 'Quick Estimate ·' in text and not window.reports and not window.dirty
            path, = (tmp_path / 'quick-estimates').glob('*.json')
            result = json.loads(path.read_text())
            assert result['event'] == event and result['benchmark_eligible'] is False
            if 'rows' in result:
                assert 'Assumption' in text
                for row in sorted(result['rows'], key=lambda r: -r['win_probability'])[:2]:
                    assert f"{row['name']} ({row['win_probability']:.2%})" in text
            else:
                assert result['ranking'][0] in text and '%' not in text
        finally:
            server.shutdown()
            thread.join()
