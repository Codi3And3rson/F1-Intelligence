"""Browse, sort and select records beyond the former 2,000-row cutoff."""
import os
from datetime import date, timedelta

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import pytest
pytest.importorskip('PySide6')
pytest.importorskip('pytestqt')
from PySide6.QtCore import Qt
from app.components.pagination import PaginatedTableModel
from app.core.state import normalize
from app.core.window import MainWindow


def history(count=2105):
    races, results, grids = [], [], []
    for i in range(count):
        when = date(2020, 1, 1) + timedelta(days=i)
        races.append([i, when.year, i + 1, when.isoformat(), f'circuit-{i}', None])
        for position in range(1, 4):
            driver = f'driver-{i}-{position}'
            results.append([i, driver, 'team', position, str(position)])
            grids.append([i, driver, 'team', position])
    return {'races': races, 'results': results, 'grids': grids}


@pytest.fixture
def window(qtbot, tmp_path):
    w = MainWindow(normalize({'unsaved_warning': False}), tmp_path)
    qtbot.addWidget(w)
    yield w
    w.dirty = False


@pytest.mark.parametrize('name,total', [('Historical Explorer', 2105), ('Circuit Intelligence', 2105),
                                       ('Driver Intelligence', 6315), ('Constructor Intelligence', 6315)])
def test_all_history_pages_reach_every_record(window, name, total):
    page = window.pages[name]
    page.set_data(history())
    assert page.model.total_rows == total
    assert page.model.rowCount() == 100
    assert not page.previous_page.isEnabled()
    assert page.next_page.isEnabled()
    page.last_page.click()
    assert page.model.offset + page.model.rowCount() == total
    assert page.model.row_values(page.model.rowCount() - 1)[0] == 2104
    assert f'{total:,} matching rows' in page.note.text()
    assert not page.next_page.isEnabled()
    page.previous_page.click()
    assert page.next_page.isEnabled()
    page.first_page.click()
    assert page.model.current_page == 0
    assert page.model.headerData(0, Qt.Orientation.Vertical) == 1


def test_filters_sizes_and_sort_reset_to_first_page(window):
    page = window.pages['Historical Explorer']
    page.set_data(history())
    page.last_page.click()
    page.search.setText('CIRCUIT-2104')
    assert page.model.total_rows == page.model.rowCount() == 1
    assert page.model.row_values(0)[0] == 2104
    assert page.model.current_page == 0
    page.search.clear()
    page.last_page.click()
    page.page_size.setCurrentText('250')
    assert page.model.current_page == 0
    assert page.model.rowCount() == 250
    page.last_page.click()
    page.year.setCurrentText('2020')
    assert page.model.current_page == 0
    assert page.model.total_rows == 366
    page.last_page.click()
    page.results.sortByColumn(0, Qt.SortOrder.DescendingOrder)
    assert page.model.current_page == 0
    assert page.model.row_values(0)[0] == 365


def test_numeric_sort_is_global_and_missing_values_stay_last():
    model = PaginatedTableModel(['number', 'text'], page_size=2)
    model.set_rows([[10, 'b'], [None, 'c'], [2, 'A'], [1, 'z']])
    model.sort(0)
    assert [model.row_values(i)[0] for i in range(2)] == [1, 2]
    model.set_page(1)
    assert [model.row_values(i)[0] for i in range(2)] == [10, None]
    model.sort(0, Qt.SortOrder.DescendingOrder)
    assert model.current_page == 0
    assert [model.row_values(i)[0] for i in range(2)] == [10, 2]
    model.sort(1)
    assert [model.row_values(i)[1] for i in range(2)] == ['A', 'b']


def test_empty_filter_and_reload_clamp_page_and_clear_selection(window):
    page = window.pages['Historical Explorer']
    page.set_data(history())
    page.last_page.click()
    page.results.selectRow(1)
    page.search.setText('no match at all')
    assert page.model.rowCount() == 0
    assert page.page_label.text() == 'Page 0 of 0'
    assert 'Rows 0–0 of 0' in page.note.text()
    assert not any(b.isEnabled() for b in (page.first_page, page.previous_page, page.next_page, page.last_page))
    assert not page.results.currentIndex().isValid()
    page.search.clear()
    page.year.setCurrentText('2025')
    page.set_data(history(2))
    assert page.year.currentText() == 'All seasons'
    assert page.model.rowCount() == 2
    assert page.page_label.text() == 'Page 1 of 1'


def test_selected_grid_tracks_sorted_page_row(window):
    page = window.pages['Historical Explorer']
    data = history()
    page.set_data(data)
    page.results.sortByColumn(0, Qt.SortOrder.DescendingOrder)
    page.next_page.click()
    page.results.selectRow(7)
    selected = page.model.row_values(7)
    page.use_grid()
    request = window.predictions.request()
    assert request['date'] == selected[3]
    assert request['entries'][0]['driver'] == f'driver-{selected[0]}-1'
    assert request['stage'] == 'grid'
    page.next_page.click()
    page.use_grid()
    assert window.predictions.request() == request  # No stale selection after paging.


def test_missing_and_partial_grid_are_explicit(window):
    page = window.pages['Historical Explorer']
    data = history(2)
    data['grids'] = [g for g in data['grids'] if g[0] == 1]
    data['grids'][0][3] = None
    page.set_data(data)
    page.results.selectRow(0)
    page.use_grid()
    assert 'No recorded starting grid' in window.statusBar().currentMessage()
    page.results.selectRow(1)
    page.use_grid()
    request = window.predictions.request()
    assert request['stage'] == 'roster'
    assert [e['grid'] for e in request['entries']] == [None,2,3]
    assert window.predictions.entries.item(0,2).text() == 'Unknown'
    assert 'Unknown positions' in window.statusBar().currentMessage()
