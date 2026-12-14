"""Run after installing Qt; offscreen on Linux, native Windows smoke separately."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import pytest
pytest.importorskip('PySide6')
pytest.importorskip('pytestqt')
from app.core.window import MainWindow
from app.core.state import normalize,PAGES

def test_workspaces(qtbot,tmp_path):
    w=MainWindow(normalize({}),tmp_path);qtbot.addWidget(w)
    for name in PAGES:w.open_page(name);assert w.tabs.tabText(w.tabs.currentIndex())==name
    assert w.tabs.count()==len(PAGES)
    w.close_tab(0);assert w.tabs.count()==len(PAGES)-1;w.open_page(PAGES[0]);assert w.tabs.count()==len(PAGES)
    w.dirty=False

def test_request_roundtrip(qtbot,tmp_path):
    w=MainWindow(normalize({}),tmp_path);qtbot.addWidget(w);r={'date':'2026-01-01','stage':'grid','entries':[{'driver':str(i),'team':'team','grid':i} for i in range(1,4)]};w.predictions.set_request(r);assert w.predictions.request()==r;w.dirty=False


def test_full_distribution_and_project_reset(qtbot, tmp_path):
    from PySide6.QtCore import Qt
    from app.core.state import project_payload
    w = MainWindow(normalize({}), tmp_path)
    qtbot.addWidget(w)
    matrix = [[.7499, .25, .0001], [.25, .5, .25], [.0001, .25, .7499]]
    rows = [dict(driver=f'driver-{i}', team='constructor', win=p[0],
                 podium=sum(p), expected_position=sum((j + 1) * v for j, v in enumerate(p)),
                 separate_retirement_indicator_probability=.1, position_probabilities=p)
            for i, p in enumerate(matrix)]
    w.predictions.show_report(dict(results=rows, training_through='2025-12-01', samples=512,
                                   request={'date': '2026-01-01'}, stage='roster',
                                   source={'attribution': 'Test source'},
                                   limitations=['Test limitation']))
    grid = w.predictions.distribution
    assert grid.rowCount() == grid.columnCount() == 3
    assert grid.horizontalHeaderItem(2).text() == 'P3'
    assert grid.verticalHeaderItem(0).text() == 'driver-0'
    assert grid.item(0, 2).text() == '<0.1'
    assert grid.item(0, 2).data(Qt.ItemDataRole.UserRole) == .0001
    assert '0.01%' in grid.item(0, 2).toolTip()
    assert 'Test source' in w.predictions.report_details.toPlainText()
    assert 'Test limitation' in w.predictions.report_details.toPlainText()
    assert '2026-01-01' in w.predictions.details.text()
    w.apply_project(project_payload({'entries': []}, PAGES[0], [PAGES[0]]))
    assert grid.rowCount() == grid.columnCount() == 0
    assert w.predictions.results.rowCount() == 0
    assert w.predictions.report_details.toPlainText() == ''


def test_distribution_replaces_previous_field(qtbot):
    from app.components.distribution import PositionDistribution
    grid = PositionDistribution()
    qtbot.addWidget(grid)
    grid.show_results([dict(driver=str(i), team='team', position_probabilities=[.25] * 4)
                       for i in range(4)])
    grid.show_results([dict(driver=str(i), team='team', position_probabilities=[1 / 3] * 3)
                       for i in range(3)])
    assert grid.rowCount() == grid.columnCount() == 3
    assert grid.item(2, 2).text() == '33.3'
