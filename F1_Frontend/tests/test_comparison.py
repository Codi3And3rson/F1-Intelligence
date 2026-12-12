"""No predictions or extraction. Live cases use existing projects and a read-only cache."""
import csv
import os
from copy import deepcopy
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
pytest.importorskip('pytestqt')
from app.core.state import normalize, read_json
from app.core.window import MainWindow
from app.services.comparison import compare
from app.services.engine import Engine
from test_report_store import forecast


@pytest.fixture
def pair():
    report = forecast()
    report['request']['event_id'] = 17
    history = dict(races=[[17, 2026, 1, '2026-01-01', 'track', None]],
                   results=[[17, '2', 'team', 1, '1'], [17, '0', 'team', 3, 'DNS'],
                            [17, '1', 'team', 2, 'DNF'], [18, '2', 'other', 2, '2']],
                   grids=[[17, str(i), 'team', i+1, str(i+1)] for i in range(3)])
    return report, history


def test_id_join_and_status(pair):
    report, history = pair
    before = deepcopy(report)
    race, inferred, rows = compare(report, history)
    assert race[0] == 17 and not inferred
    assert {r[0]: r[4:] for r in rows} == {
        '0': ('DNS', 3, 1), '1': ('DNF', 2, 0), '2': ('1', 1, 1)}
    assert report == before


@pytest.mark.parametrize('change,reason', [
    (lambda f,h: f['request'].update(event_id=88), 'ID 88'),
    (lambda f,h: f.update(event_id=88), 'conflicting event IDs'),
    (lambda f,h: f['request'].update(date='2026-02-02'), 'dated 2026-01-01'),
    (lambda f,h: h.update(results=[]), 'No local race results'),
    (lambda f,h: h['results'].pop(0), 'Forecast only.*2'),
    (lambda f,h: h['results'][0].__setitem__(1, 'new'), 'Forecast only.*2.*Classification only.*new'),
    (lambda f,h: h['results'][0].__setitem__(2, 'new'), 'forecast team team, local team new'),
    (lambda f,h: h['results'].append(h['results'][0]), 'Duplicate local result'),
    (lambda f,h: h['results'][0].__setitem__(3, 3), 'classification order'),
    (lambda f,h: f['request']['entries'].pop(), 'saved request differ'),
    (lambda f,h: f['request'].pop('event_id'), 'No saved event ID or database hash'),
    (lambda f,h: f['source'].update(database_sha256='wrong'), 'SHA-256'),
])
def test_no_partial_scores(pair, change, reason):
    change(*pair)
    with pytest.raises(ValueError, match=reason):
        compare(*pair)


def test_ambiguous_date(pair):
    report, history = pair
    report['request'].pop('event_id')
    history['races'].append([19, 2026, 2, '2026-01-01', 'other', None])
    with pytest.raises(ValueError, match='2 local events'):
        compare(report, history)


def test_refresh_missing_results_and_clean_request(pair, qtbot, tmp_path):
    report, history = pair
    window = MainWindow(normalize(dict(unsaved_warning=False)), tmp_path)
    qtbot.addWidget(window)
    explorer = window.pages['Historical Explorer']
    explorer.set_data(history)
    explorer.results.selectRow(0)
    explorer.use_grid()
    page = window.predictions
    assert page.request() == dict(event_id=17, date='2026-01-01', stage='grid',
        entries=[dict(driver=str(i), team='team', grid=i+1) for i in range(3)])
    page.show_report(report)
    page.date.setText('2026-01-02')
    assert 'event_id' not in page.request()
    page.set_editor_visible(False)
    window.show()
    tab = page.comparison
    page.report_tabs.setCurrentWidget(tab)
    assert tab.table.rowCount() == 3 and 'Event 17' in tab.title.text(), tab.summary.text()
    explorer.set_data(dict(history, results=[]))
    assert tab.table.rowCount() == 0 and 'No local race results' in tab.summary.text()
    assert 'error' not in tab.summary.text()
    explorer.set_data(history)
    assert tab.table.rowCount() == 3
    window.clear_reports()
    assert tab.table.rowCount() == 0 and not tab.summary.text()


@pytest.mark.skipif(not (os.getenv('F1_TEST_REPLAYS') and os.getenv('F1_TEST_ENGINE')),
                    reason='Existing local replay projects and SQLite cache required')
@pytest.mark.parametrize('name,event_id,count,winner', [
    ('2026 Abu Dhabi GP', 1172, 22, 'max-verstappen'),
    ('2025 British GP', 1137, 20, 'lando-norris'),
])
def test_saved_replay(qtbot, tmp_path, monkeypatch, name, event_id, count, winner):
    folder = Path(os.environ['F1_TEST_REPLAYS']) / name
    project = folder / (name + '.f1project')
    original = read_json(project)['reports']['forecast']
    with next(folder.glob('*comparison.csv')).open(encoding='utf-8-sig') as stream:
        expected = {r['Driver']: r for r in csv.DictReader(stream)}
    settings = normalize(dict(engine_root=os.environ['F1_TEST_ENGINE'], unsaved_warning=False))

    def forbidden(*args, **kwargs):
        pytest.fail('Restoring or comparing a project launched a task')

    monkeypatch.setattr(Engine, 'command', forbidden)
    monkeypatch.setattr(MainWindow, 'start_task', forbidden)
    for profile in ['opened', 'reopened']:
        w = MainWindow(settings, tmp_path / profile, project)
        qtbot.addWidget(w)
        w.open_page('Prediction Centre')
        w.show()
        page = w.predictions
        draft = page.request(False)
        tab = page.comparison
        page.report_tabs.setCurrentWidget(tab)
        assert tab.table.rowCount() == count, tab.summary.text()
        assert f'Event {event_id}' in tab.title.text()
        assert winner in tab.summary.text() and 'ID resolved by date' in tab.summary.text()
        for i in range(count):
            row = [tab.table.item(i, j).text() for j in range(7)]
            ref = expected[row[0]]
            assert int(row[5]) == int(ref['Actual source order'])
            assert row[4] == (ref.get('Actual classification') or ref['Actual result'])
            assert float(row[3]) == pytest.approx(float(ref['Expected finish']), abs=.001)
        assert page.request(False) == draft and w.process is None
        assert read_json(w.reports['forecast']) == original
        print(name, profile, tab.summary.text())
        if profile == 'opened':
            project = tmp_path / 'copy.f1project'
            w.project = project
            assert w.save_project()
            assert read_json(project)['request'] == draft
            w.close()
