import json
import os
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('pytestqt')
from app.core.state import normalize, read_json
from app.core.window import MainWindow
from app.components.driver_form import NA
from app.services.driver_form import VERSION


@pytest.fixture
def page(qtbot, tmp_path):
    w = MainWindow(normalize({'driver_form_path': str(tmp_path / 'cards.json')}), tmp_path)
    qtbot.addWidget(w)
    w.open_page('Driver Intelligence')
    w.show()
    view = w.pages['Driver Intelligence']
    view.views.setCurrentIndex(1)
    return view


def example():
    event = dict(driver_id='a', constructor_id='haas', round=2, started=True, status='8',
                 classified_position=8, numbered_grid=None, grid_status='pit_lane',
                 positions_gained=None, retirement_reason=None, disposition='no_retirement_recorded',
                 qualifying_ahead=None, qualifying_teammate=None)
    card = dict(driver_id='a', name='A', starts=1, events=[event], qualifying_decisions=0,
                qualifying_ahead=0, qualifying_timed_pairs=0, qualifying_median_faster_pct=None,
                numbered_gain_samples=0, median_positions_gained=None)
    return dict(year=2026, source=dict(version=VERSION), driver_cards=[card], practice_only=[])


def test_missing_and_recovery(page):
    form = page.form
    assert NA in form.counts.text()
    Path(form.path()).write_text(json.dumps(example()))
    form.reload()
    assert form.driver.currentText() == 'A'
    assert [v.text() for v, _ in form.values] == ['1', NA, NA, NA]
    assert [form.events.item(0, i).text() for i in (2, 4, 5, 6)] == ['Pit lane', NA, NA, NA]


@pytest.mark.parametrize('bad', ['{', 'null', '[]', json.dumps(dict(example(), year=2027)),
                                 json.dumps(dict(example(), source=dict(version='v2026.22.0'))),
                                 json.dumps(dict(example(), driver_cards=[{}]))])
def test_invalid_form_leaves_history_usable(page, bad):
    Path(page.form.path()).write_text(bad)
    page.form.reload()
    assert page.form.pages.isHidden() and NA in page.form.counts.text()
    page.views.setCurrentIndex(0)
    assert page.results.isVisible() and page.search.isEnabled()


@pytest.mark.skipif(not os.getenv('F1_TEST_FORM'), reason='Provide the pinned export')
def test_pinned_export(page):
    path = os.environ['F1_TEST_FORM']
    page.window.settings['driver_form_path'] = path
    form = page.form
    form.reload()
    assert form.driver.count() == 25 and form.practice.rowCount() == 12
    assert '497 starts' in form.counts.text()
    for card in read_json(path)['driver_cards']:
        form.driver.setCurrentText(card['name'])
        assert form.values[0][0].text() == str(card['starts'])
        assert form.events.rowCount() == len(card['events'])
        for i, row in enumerate(reversed(card['events'])):
            cells = [form.events.item(i, j).text() for j in range(8)]
            assert cells[0] == f"R{row['round']}"
            assert cells[1].lower().replace(' ', '-') == row['constructor_id']
            assert cells[3] == row['status']
            if row['grid_status'] == 'pit_lane':
                assert cells[2] == 'Pit lane' and cells[4] == NA
            if row['positions_gained'] is not None:
                assert int(cells[4]) == row['positions_gained']
            if row['retirement_reason']:
                assert row['retirement_reason'] in cells[7]
    form.driver.setCurrentText('Ryō Hirakawa')
    assert form.teams.text() == 'Haas  R19' and form.values[0][0].text() == '1'
    form.driver.setCurrentText('Liam Lawson')
    assert form.teams.text() == 'Racing Bulls  R1–11   →   Red Bull  R12–14   →   Racing Bulls  R15–23'

def test_separate_samples_and_classified_retirement(page):
    data = example()
    card = data['driver_cards'][0]
    event = card['events'][0]
    event.update(qualifying_ahead=False, qualifying_teammate='b',
                 disposition='mechanical_label', retirement_reason='Gearbox')
    card.update(qualifying_decisions=1)
    form = page.form
    path = Path(form.path())
    path.write_text(json.dumps(data))
    form.reload()
    assert form.values[1][0].text() == '0–1'
    assert form.values[2][0].text() == NA
    assert form.events.item(0, 3).text() == '8'
    assert 'Gearbox' in form.events.item(0, 7).text()
    path.write_text('{')
    form.reload()
    assert form.driver.count() == 0 and form.pages.isHidden()


@pytest.mark.skipif(not os.getenv('F1_TEST_FORM'), reason='Requires the pinned v2 export')
def test_recent_seats_reliability(page):
    path = os.environ['F1_TEST_FORM']
    if read_json(path).get('schema_version') != 2:
        pytest.skip('Legacy export')
    page.window.settings['driver_form_path'] = path
    form = page.form
    form.reload()
    ctx = form.context
    form.driver.setCurrentText('Liam Lawson')
    assert [ctx.stints.item(i,2).text() for i in range(3)] == ['11','3','9']
    assert '20' in ctx.latest.text() and '9' in ctx.latest.text()
    assert ctx.lineups.rowCount() == 6
    assert ctx.form.item(0,4).text() == '2.80   (n = 5)'
    assert ctx.form.item(1,3).text() == '8   (n = 10)'
    assert ctx.duels.item(1,1).text() == 'Max Verstappen'
    assert ctx.duels.item(1,4).text() == '0–2   (n = 2)'
    form.driver.setCurrentText('Ryō Hirakawa')
    assert ctx.stints.rowCount() == 1 and ctx.stints.item(0,2).text() == '1'
    assert 'R8 Haas' in ctx.practice.text() and 'R11 Haas' in ctx.practice.text()
    assert ctx.form.item(0,1).text() == '1'
    form.driver.setCurrentText('Fernando Alonso')
    assert int(ctx.reliability.item(2,5).text()) > 0
    assert any(ctx.reasons.item(i,3).text() == 'Unknown cause' for i in range(ctx.reasons.rowCount()))
    form.driver.setCurrentText('Alexander Albon')
    assert ctx.reliability.item(2,6).text() == '1'
    assert ctx.form.item(2,6).text() == '2'
    assert ctx.form.item(2,5).text() == '6'
    assert ctx.form.item(2,2).text() == '16'


@pytest.mark.skipif(not os.getenv('F1_TEST_FORM'),reason='Requires timeline export')
def test_seat_timeline(page):
    path = os.environ['F1_TEST_FORM']
    if not any(c.get('announced_substitutions') for c in read_json(path)['driver_cards']):
        pytest.skip('Earlier export')
    page.window.settings['driver_form_path'] = path
    form = page.form
    form.reload()
    form.context.setCurrentIndex(1)
    view = form.context.timeline
    for driver,n in [('Liam Lawson',9),('Yuki Tsunoda',4),('Rafael Câmara',4),('Ryō Hirakawa',5)]:
        form.driver.setCurrentText(driver)
        assert view.isVisible() and view.grid.rowCount()==n
        assert view.source.isEnabled()
    assert 'FP1 · Not available' == view.grid.item(4,4).text()
    assert view.recap.isVisible() and 'one lap' in view.detail.text()
    assert 'Started · P10' in view.grid.item(3,4).text()
    assert view.grid.item(2,3).text()=='FP1'
    form.driver.setCurrentText('Rafael Câmara')
    assert 'Started · P16' in view.grid.item(1,4).text()
    view.grid.setCurrentCell(0,0)
    assert 'date only' in view.detail.text()
    form.driver.setCurrentText('Liam Lawson')
    assert 'Racing Bulls' in view.grid.item(8,1).text()
    assert 'Red Bull' in view.grid.item(3,1).text()
    assert 'reserve duties' in view.detail.text()
    form.driver.setCurrentText('Alexander Albon')
    assert form.context.seat_views.currentIndex()==1 and not view.rows
