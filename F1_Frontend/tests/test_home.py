"""Desktop home, verified local evidence and forecast consent boundaries."""
import json
import os
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from app.core.state import normalize, PAGES
from app.core.window import MainWindow
from app.services import records


@pytest.fixture
def home(qtbot, tmp_path, monkeypatch):
    for key in ('F1_ASK_SERVER', 'F1_ASK_MODEL', 'F1_ASK_PORT'):
        monkeypatch.delenv(key, raising=False)
    config = {k: os.getenv('F1_TEST_'+v, '') for k, v in
              [('engine_root', 'ENGINE'), ('data_root', 'DATA'), ('project_location', 'REPLAYS'),
               ('driver_form_path', 'FORM'), ('engine_python', 'PYTHON')]}
    if not all(config.values()):
        pytest.skip('Requires the local desktop cache, timeline and replays')
    monkeypatch.setenv('F1_ENGINE_CACHE', str(Path(config['engine_root'])/'cache'))
    window = MainWindow(normalize(config), tmp_path)
    qtbot.addWidget(window)
    window.show_home()
    window.show()
    return window.home


def test_demo_offline(home, qtbot):
    window = home.host
    path = Path(window.settings['project_location'])/'2025 British GP/2025 British GP forecast.json'
    before = path.read_bytes()
    norris, = [r for r in json.loads(before)['results'] if r['driver'] == 'lando-norris']
    assert format(norris['win'], '.2%') == '9.59%'
    assert home.intro.isVisible()
    home.demo.click()
    claim = home.current['turns'][-1]
    assert claim['verdict'] == 'Partly true'
    assert 'P3' in claim['sources']['Grid'] and 'P1' in claim['sources']['Race']
    home.toggle.click()
    assert '1137' in home.evidence.toPlainText()
    home.next.click()
    replay = home.current['turns'][-1]
    assert replay['kind'] == 'Retrospective replay' and '9.59%' in replay['text']
    assert home.panel.server.process is None
    home.compare.click()
    view = window.predictions.comparison
    assert window.predictions.report_tabs.currentWidget() is view and view.isVisible()
    assert view.table.rowCount() == 20 and '1137' in view.title.text()
    assert view.report['results'] == json.loads(before)['results']
    qtbot.keyClick(window, Qt.Key_A, Qt.ControlModifier | Qt.ShiftModifier)
    qtbot.waitUntil(home.isVisible)
    assert home.current['turns'] == [claim, replay] and view.report is None
    assert not window.dirty and not window.reports and before == path.read_bytes()
    home.new.click()
    home.restore(home.recent.item(0))
    assert home.current['turns'] == [claim, replay]
    assert json.loads(home.path.read_bytes())['chats'][0] == home.current


def test_history_context_and_seats(home, qtbot):
    home.starters[0].click()
    qtbot.keyClick(home.question, Qt.Key_Return)
    assert home.current['turns'][-1]['kind'] == 'Historical Result'
    home.submit('What about qualifying?')
    assert 'Qualifying' in home.chip.text() and 'Silverstone' in home.chip.text()
    assert 'Max Verstappen' in home.current['turns'][-1]['text']
    home.submit('Did Hirakawa start the race at Las Vegas in 2026?')
    turn = home.current['turns'][-1]
    assert 'Las Vegas' in home.chip.text() and turn['verdict'] == 'Contradicted'
    assert 'one lap' in turn['text'] and 'Bearman' in turn['text'] and 'Camara' in turn['text']
    home.submit('Did Hirakawa drive in FP1?')
    assert home.current['turns'][-1]['verdict'] == 'Verified'
    assert 'Team recap' in home.current['turns'][-1]['sources']


def test_partial_question_and_absent_replay(home, tmp_path):
    home.submit('Did Norris win Silverstone from pole?')
    assert home.current['turns'][-1]['text'] == 'Which season?'
    home.submit('2025')
    assert home.current['turns'][-1]['verdict'] == 'Partly true'
    home.host.settings['project_location'] = str(tmp_path)
    home.submit(records.FOLLOW)
    turn = home.current['turns'][-1]
    assert 'No unique' in turn['text'] and '%' not in turn['text'] and not home.compare.isVisible()


def test_all_workspaces(home):
    home.advanced.click()
    assert home.host.navigation.isVisible()
    for page in PAGES:
        home.host.open_page(page)
        assert home.host.tabs.currentWidget() is home.host.pages[page]
    home.host.show_home()
    assert home.isVisible()


def test_offline_separate_consent(home, monkeypatch, qtbot):
    if not os.getenv('F1_TEST_ASK_EVIDENCE'):
        pytest.skip('Needs prospective evidence')
    monkeypatch.setenv('F1_ASK_EVIDENCE', os.environ['F1_TEST_ASK_EVIDENCE'])
    home.starters[2].click()
    home.send.click()
    wait = lambda: qtbot.waitUntil(lambda: home.panel.worker is None, timeout=60000)
    wait()
    first = home.current['state']['event']
    assert home.use.isVisible() and 'assumes' in home.current['turns'][-1]['text']
    assert not (home.host.state_dir/'quick-estimates').exists()
    home.use.click()
    wait()
    assert home.current['state']['estimate']['event'] == first
    home.submit('What about round two?')
    assert not home.use.isVisible()
    wait()
    second = home.current['state']['event']
    assert first != second and 'estimate' not in home.current['state'] and home.use.isVisible()
    home.use.click()
    wait()
    assert home.current['state']['estimate']['event'] == second
    assert len(list((home.host.state_dir/'quick-estimates').glob('*.json'))) == 2
    home.submit('What about qualifying?')
    assert home.current['state']['event'] == second and 'Qualifying' in home.chip.text()
    assert not home.use.isVisible()
    home.submit(records.DEMO)
    assert not home.use.isVisible() and 'estimate' not in home.current['state']


def test_partial_conflicting_and_pit_lane():
    event = dict(id=1, year=2025)
    rows = [dict(type='RACE_RESULT', driver_id='lando-norris', position_text='1')]
    check = lambda: records.describe({}, event, rows, records.words(records.DEMO), 'Race')
    assert check()['verdict'] == records.UNKNOWN
    rows.append(dict(type='STARTING_GRID_POSITION', driver_id='lando-norris', position_text='PL'))
    assert check()['table'][1][1] == 'Pit lane' and check()['verdict'] == 'Partly true'
    rows.append(dict(rows[-1], position_text='1'))
    assert check()['verdict'] == records.UNKNOWN and 'disagree' in check()['text']
    assert 'Pit lane' in check()['sources']['Grid'] and 'P1' in check()['sources']['Grid']



def test_no_unverified_replay_or_stale_compare(home, tmp_path):
    source = Path(home.host.settings['project_location'])/'2025 British GP/2025 British GP forecast.json'
    target = tmp_path/'mock'/'forecast.json'
    target.parent.mkdir()
    target.write_bytes(source.read_bytes())
    home.host.settings['project_location'] = str(tmp_path)
    home.demo.click()
    home.next.click()
    assert home.compare.isVisible()
    obj = json.loads(target.read_bytes())
    obj['results'][0]['win'] = .8
    target.write_text(json.dumps(obj))
    home.compare.click()
    assert home.isVisible() and 'changed' in home.note.text()
    home.submit(records.FOLLOW)
    assert not home.compare.isVisible()
    assert '%' not in home.current['turns'][-1]['text']


def test_switch_and_claim_parts(home):
    home.submit('Did Norris win Silverstone in 2025?')
    assert home.current['turns'][-1]['verdict'] == 'Verified'
    home.submit('Did Norris start from pole?')
    assert home.current['turns'][-1]['verdict'] == 'Contradicted'
    home.submit('What about Monza?')
    assert 'Monza' in home.chip.text()
    home.submit('Did he win?')
    assert home.current['turns'][-1]['text'] == 'Which driver?'
    home.submit('Verstappen')
    assert home.current['turns'][-1]['verdict'] == 'Verified'
    home.submit('Switch to Atlantis')
    assert 'Monza' not in home.chip.text() and not home.use.isVisible()

def test_bundled_sample_without_data_or_model(qtbot, tmp_path, monkeypatch):
    monkeypatch.setenv('F1_ENGINE_CACHE', str(tmp_path / 'missing-cache'))
    for key in ('F1_ASK_SERVER', 'F1_ASK_MODEL', 'F1_ASK_PORT'):
        monkeypatch.delenv(key, raising=False)
    window = MainWindow(normalize({}), tmp_path)
    qtbot.addWidget(window)
    window.show_home()
    window.show()
    home = window.home
    home.demo.click()
    sample = home.current['turns'][-1]
    assert sample['kind'] == 'Sample demo' and sample['verdict'] == 'Partly true'
    assert 'P3' in sample['text']
    assert 'creativecommons.org/licenses/by/4.0/' in sample['sources']['Sample data']
    assert not home.next.isVisible() and not home.compare.isVisible()
    assert home.panel.server.process is None
    home.submit(records.DEMO)
    assert home.current['turns'][-1]['verdict'] == records.UNKNOWN
