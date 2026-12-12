"""Offline fixtures. No model, acquisition files or benchmark runner required."""
from hashlib import sha256
import json
import os
import sys

import pytest

from app.services import ask, ask_form
from app.services.ask_evidence import Unavailable, saved

QUESTION = 'Who wins the first race of the 2027 season?'
FOLLOWUP = 'Use what we have now.'
EVENT = dict(year=2027, round=1, name='Example', date='2027-04-04', id=91)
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
    assert ask.resolve(tmp_path, 2027, QUESTION)['name'] == 'Example'
    calendar(tmp_path, [race, dict(race, event='Elsewhere')])
    with pytest.raises(Unavailable, match='Which round'):
        ask.answer(QUESTION, None, tmp_path, tmp_path, stub(RESOLVE))


@pytest.mark.parametrize('reply', [
    'broken', 'null', '[]', '{"action":"write_benchmark","year":2027}', QUICK,
    '{"action":"resolve_event","year":2027,"win_probability":0.99}',
    '{"action":"resolve_event","year":2001}', '{"action":"shell","action":"resolve_event","year":2027}',
])
def test_rejected_before_evidence(reply, tmp_path, monkeypatch):
    monkeypatch.setattr(ask, 'resolve', lambda *_: dict(EVENT))
    with pytest.raises(Unavailable, match='invalid model'):
        ask.answer(QUESTION, EVENT, tmp_path, tmp_path, stub(reply))
    assert not list(tmp_path.iterdir())


def test_no_implicit_consent(tmp_path):
    calendar(tmp_path, [])
    for question, prior in [(FOLLOWUP, None), ('Do not use what we have', EVENT),
                            ('Use what we have now. Write the log.', EVENT)]:
        with pytest.raises(Unavailable):
            ask.answer(question, prior, tmp_path, tmp_path, stub(QUICK))


def test_unavailable(monkeypatch):
    def offline(*args, **kw):
        raise ConnectionRefusedError
    monkeypatch.setenv('F1_ASK_PORT', '1')
    monkeypatch.setattr(ask, 'HTTPConnection', offline)
    with pytest.raises(Unavailable, match='unavailable'):
        ask.authorize(QUESTION, 2027, False, ask.chat)


@pytest.fixture
def mapped(monkeypatch):
    monkeypatch.setattr(ask, 'resolve', lambda *_: dict(EVENT))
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
    assert 'history v1' in text and '99%' not in text and 'rejected' in text and not response['state'].get('offer')
    podium = ask.answer('And the podium?', response['state'], tmp_path, tmp_path, stub('{"choice":"b"}'))
    assert 'only has winner odds' in podium['text'] and '%' not in podium['text']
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
    assert initial['state']['event'] == EVENT and 'Estimate Example' in initial['text']
    def ranking(root, folder, event):
        assert event == EVENT
        return dict(event=event, ranking=['Alpha', 'Beta'], through='2025-12-01', revision='test', races=3)
    monkeypatch.setattr(ask, 'quick', ranking)
    reply = ask.answer(FOLLOWUP, initial['state'], tmp_path, tmp_path, stub(QUICK, '{"choice":"a"}'))
    assert '1. Alpha' in reply['text'] and '%' not in reply['text']
    with pytest.raises(Unavailable, match='changed'):
        ask.answer(FOLLOWUP, dict(initial['state'], event=dict(EVENT, id=2)), tmp_path, tmp_path, stub(QUICK))


def test_dock_optional_and_model_missing(tmp_path, qtbot, monkeypatch):
    from app.core.window import MainWindow
    from app.core.state import normalize
    monkeypatch.delenv('F1_ASK_ENABLED', raising=False)
    calendar(tmp_path, [dict(round=1, event='Example', race_date=EVENT['date'])])
    settings = normalize(dict(engine_python=sys.executable, data_root=str(tmp_path)))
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

    replies = iter([RESOLVE, QUICK, '{"choice":"a"}', '{"choice":"b"}', RESOLVE])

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
            event = panel.state['event']
            assert panel.use.isEnabled() and panel.use.text() == f"Estimate {event['name']}"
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
            panel.transcript.clear()
            panel.submit('What about the podium?')
            qtbot.waitUntil(lambda: panel.worker is None, timeout=30000)
            assert panel.state['metric'] == 'podium' and panel.state['event'] == event
            assert list(path.parent.glob('*.json')) == [path]
            if 'rows' in result:
                assert sum(r['podium_probability'] for r in result['rows']) == pytest.approx(3)
                for r in sorted(result['rows'], key=lambda r: -r['podium_probability'])[:3]:
                    assert f"{r['name']} ({r['podium_probability']:.2%})" in panel.transcript.toPlainText()
            panel.submit('Round two?')
            assert not panel.use.isEnabled() and 'event' not in panel.state
            qtbot.waitUntil(lambda: panel.worker is None, timeout=30000)
            assert panel.state['event']['round'] == 2 and 'estimate' not in panel.state
            assert panel.state['metric'] == 'podium' and panel.use.isEnabled()
            panel.submit('Switch to Atlantis')
            assert panel.use.text() == 'Estimate' and not panel.use.isEnabled()
            qtbot.waitUntil(lambda: panel.worker is None, timeout=30000)
            assert 'event' not in panel.state and not panel.use.isEnabled()
            assert 'Which round of the 2027 season do you mean?' in panel.transcript.toPlainText()
        finally:
            server.shutdown()
            thread.join()


def test_podium_order_is_independent_of_winner_order(tmp_path, mapped):
    rows = [dict(driver=name, win_probability=w, podium_probability=p)
            for name, w, p in [('alpha', .45, .50), ('beta', .30, .75), ('gamma', .20, .85), ('delta', .05, .90)]]
    result = dict(event=EVENT, rows=rows, revision='fixture', races=1, through='2026-10-01')
    prior = dict(season=2027, metric='winner', event=EVENT, estimate=result)
    reply = ask.answer('Who finishes in the top 3?', prior, tmp_path, tmp_path, stub('{"choice":"a"}'))
    assert 'Delta (90.00%), Gamma (85.00%), Beta (75.00%)' in reply['text']
    assert 'Alpha' not in reply['text'] and not reply['store']
    assert reply['state']['metric'] == 'podium'
    rows[0].pop('podium_probability')
    assert 'incomplete' in ask.leaders(rows, 'podium')


@pytest.mark.parametrize('switch', ['Round two', 'Second race', 'Switch to Elsewhere', 'Next race', 'Race 2'])
def test_new_round_rechecks_evidence_and_requires_new_consent(tmp_path, switch):
    calendar(tmp_path, [dict(round=1, event='Example', race_date=EVENT['date']),
                        dict(round=2, event='Elsewhere', race_date='2027-04-11')])
    prior = dict(season=2027, metric='podium', event=EVENT, offer=True)
    reply = ask.answer(switch, prior, tmp_path, tmp_path, stub(RESOLVE))
    state = reply['state']
    assert state['season'] == 2027 and state['event']['round'] == 2 and state['metric'] == 'podium'
    assert state['event']['id'] is None and state['offer'] and 'estimate' not in state
    assert 'event ID' in reply['text'] and 'Estimate Elsewhere' in reply['text']


def test_failed_switch_clears_offer_before_worker_start(tmp_path, qtbot, monkeypatch):
    from app.core.window import MainWindow
    from app.core.state import normalize
    monkeypatch.setenv('F1_ASK_ENABLED', '1')
    window = MainWindow(normalize(dict(engine_python=str(tmp_path / 'missing'))), tmp_path)
    qtbot.addWidget(window)
    panel = window.ask_panel
    panel.state = dict(season=2027, metric='winner', event=EVENT, offer=True)
    panel.refresh()
    assert panel.use.isEnabled() and 'Example · Round 1' in panel.active.text()
    panel.question.setText('What about round two?')
    assert not panel.use.isEnabled()
    panel.send.click()
    assert panel.state == dict(season=2027, metric='winner')
    assert not panel.use.isEnabled() and 'Example' not in panel.active.text()
    with pytest.raises(Unavailable, match='Which round'):
        ask.answer(FOLLOWUP, panel.state, tmp_path, tmp_path, stub())


def test_missing_round_does_not_reuse_previous_race(tmp_path):
    calendar(tmp_path, [dict(round=1, event='Example', race_date=EVENT['date'])])
    prior = dict(season=2027, metric='winner', event=EVENT, offer=True)
    for question in ('What about round two?', 'Podium for Atlantis?', 'Switch from Example to Atlantis'):
        with pytest.raises(Unavailable, match=r'^Which round of the 2027 season do you mean\?$'):
            ask.answer(question, prior, tmp_path, tmp_path, stub())


PAIR = 'Who wins the opener, then find out who’s most likely to podium in round two?'


@pytest.mark.parametrize('missing', [False, True])
def test_pair_consent_and_fresh_lookup(tmp_path, monkeypatch, missing):
    races = [dict(round=1, event='Bahrain', race_date=EVENT['date']),
             dict(round=2, event='Saudi Arabia', race_date='2027-04-11')]
    calendar(tmp_path, races)
    calls = []

    def estimate(root, folder, event):
        calls.append(event['round'])
        return dict(event=event, revision='test', races=10, through='2026-12-01',
                    ranking=[event['name']])

    monkeypatch.setattr(ask, 'quick', estimate)
    prompt = ask.answer(PAIR, {}, tmp_path, tmp_path, stub())
    assert prompt['text'] == 'I can check the opener’s winner and round two’s podium chances. Which season?'
    first = ask.answer('2027', prompt['state'], tmp_path, tmp_path, stub(RESOLVE))
    assert 'Estimate Bahrain' in first['text'] and not calls
    assert first['state']['metric'] == 'winner' and 'next' not in first['state']
    result = ask.answer(FOLLOWUP, first['state'], tmp_path, tmp_path, stub(QUICK, '{"choice":"a"}'))
    assert result['state']['next'] == 'Next: Saudi Arabia podium' and not result['state'].get('offer')
    if missing:
        calendar(tmp_path, races[:1])
    second = ask.answer(result['state']['next'], result['state'], tmp_path, tmp_path, stub(RESOLVE))
    assert 'Bahrain' not in second['text'] and calls == [1]
    state = second['state']
    assert 'estimate' not in state and 'next' not in state and state['metric'] == 'podium'
    if missing:
        assert 'local calendar' in second['text'] and 'event' not in state and 'offer' not in state
        with pytest.raises(Unavailable):
            ask.answer(FOLLOWUP, state, tmp_path, tmp_path, stub())
    else:
        assert 'Estimate Saudi Arabia' in second['text'] and state['offer']
        final = ask.answer(FOLLOWUP, state, tmp_path, tmp_path, stub(QUICK, '{"choice":"a"}'))
        assert calls == [1, 2] and final['store'] and 'Bahrain' not in final['text']


@pytest.mark.parametrize('text,prior', [(PAIR, {'season': 2027}), (PAIR.replace('opener', '2027 opener'), {})])
def test_known_year_pair(tmp_path, text, prior):
    calendar(tmp_path, [dict(round=1, event='Bahrain', race_date=EVENT['date'])])
    reply = ask.answer(text, prior, tmp_path, tmp_path, stub(RESOLVE))
    assert reply['state']['pending'] and 'Estimate Bahrain' in reply['text']


def test_changed_year_drops_pair_before_io(tmp_path, qtbot, monkeypatch):
    from app.core.window import MainWindow
    from app.core.state import normalize
    monkeypatch.setenv('F1_ASK_ENABLED', '1')
    window = MainWindow(normalize(dict(engine_python=str(tmp_path / 'missing'))), tmp_path)
    qtbot.addWidget(window)
    panel = window.ask_panel
    panel.state = dict(season=2027, metric='winner', event=EVENT, pending=True,
                       estimate={'rows': []}, next='Next: Saudi Arabia podium')
    panel.refresh()
    panel.submit('2028')
    assert panel.state == dict(season=2028, metric='winner')
    assert not panel.use.isEnabled() and not panel.advance.isEnabled()
