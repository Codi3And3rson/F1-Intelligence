"""Selected-event metadata stays scoped and never turns unknown coverage into zero."""
import os
from copy import deepcopy
from datetime import date, timedelta
from types import SimpleNamespace

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import pytest
pytest.importorskip('PySide6')
pytest.importorskip('pytestqt')
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel
from app.components.event_details import EventDetails
from app.workspaces.pages import Historical


def nomination(event, compounds):
    return {
        'event': event, 'hard': compounds[0], 'medium': compounds[1], 'soft': compounds[2],
        'source_id': 'F1-SRC-043', 'source_url': 'https://example.test/tyres/' + event,
        'published_at_utc': '2025-12-01T12:00:00+00:00',
        'published_local': '2025-12-01T13:00', 'publisher_timezone': 'Europe/Amsterdam',
        'publication_timing': 'recorded_before_race_date',
    }


def session():
    return {
        'session': 'Race', 'acquisition_status': 'results_present',
        'f1db_result_rows': 22, 'jolpica_entry_rows': 0, 'jolpica_nondeleted_lap_rows': None,
        'fia_files_saved_verified': 0, 'fia_files_indexed': None,
        'openf1_telemetry': 'indexed_session_only',
        'raw_car_position_telemetry': 'not verified in local archive',
        'permitted_usage': 'Restricted inputs remain separate from coverage.',
        'evidence_note': 'Local inventory fixture; no raw telemetry payload.',
        'source_independence': 'not established', 'publisher_reference': None,
        'openf1_start_utc': '2026-01-01T13:00:00+00:00',
    }


def history_payload():
    races = [[i, 2026, i, (date(2026, 1, 1) + timedelta(days=i - 1)).isoformat(),
              f'circuit-{i}', None] for i in range(1, 106)]
    metadata = {
        'events': {
            '1': {'tyre_nomination': nomination('First', ('C1', 'C2', 'C3')),
                  'sessions': [session()], 'coverage_status': 'available'},
            '105': {'tyre_nomination': nomination('Last', ('C3', 'C4', 'C5')),
                    'sessions': [], 'coverage_status': 'not_indexed'},
        },
        'availability': [{
            'future_use': 'Car and position telemetry', 'current_evidence_state': 'NOT_VERIFIED',
            'locally_verified_basis': 'Session catalogs only.', 'source_ids': 'F1-SRC-012|F1-SRC-087',
            'outstanding_gap': 'No locally verified raw samples.',
            'cutoff_or_usage_caution': 'An index is not evidence of sample availability.',
        }],
        'sources': {'tyres': {'source_id': 'F1-SRC-043', 'sha256': 'fixture-hash',
                              'local_path': 'DATA/06_TYRES/reference.json'}},
        'diagnostics': ['Optional weather inventory not loaded.'],
    }
    return {'races': races, 'results': [], 'grids': [], 'event_metadata': metadata}


@pytest.fixture
def page(qtbot):
    host = SimpleNamespace(start_task=lambda *_: None)
    view = Historical(host, 'Historical Explorer')
    qtbot.addWidget(view)
    return view


def test_selected_nomination_displays_compounds_source_and_publication(page):
    page.set_data(history_payload())
    page.results.selectRow(0)
    details = page.event_details
    assert details.compounds.text() == 'Hard C1  ·  Medium C2  ·  Soft C3'
    assert 'Round 1 · First · 2026-01-01' in details.event_title.text()
    text = details.tyre_details.toPlainText()
    assert 'F1-SRC-043' in text
    assert '2025-12-01T12:00:00+00:00' in text
    assert 'Europe/Amsterdam' in text
    assert 'https://example.test/tyres/First' in text
    assert 'A separate forecast cutoff has not been verified.' in text
    assert 'degradation are not measured' in text


def test_counts_distinguish_unknown_zero_and_indexed_only(page):
    page.set_data(history_payload())
    page.results.selectRow(0)
    details = page.event_details
    cells = [details.session_table.item(0, col).text() for col in range(7)]
    assert cells == ['Race', 'Results present', '22', '0', 'Unknown',
                     'Index only', '0 / Unknown']
    assert 'an index is not a downloaded payload' in details.coverage_note.text()
    notes = details.session_details.toPlainText()
    assert 'not verified in local archive' in notes
    assert 'Restricted inputs remain separate from coverage.' in notes
    assert 'not established' in notes
    assert 'Publisher reference: Unknown' in notes


def test_unmatched_event_clears_previous_nomination_without_claiming_absence(page):
    page.set_data(history_payload())
    page.results.selectRow(0)
    page.results.selectRow(1)
    details = page.event_details
    assert 'circuit-2' in details.event_title.text()
    assert details.compounds.text() == 'No matched local tyre nomination.'
    assert 'does not mean the supplier made no nomination' in details.tyre_details.toPlainText()
    assert 'https://example.test' not in details.tyre_details.toPlainText()
    assert details.session_table.rowCount() == 0
    assert details.session_details.toPlainText() == ''
    assert 'availability is unknown' in details.coverage_note.text()


def test_metadata_selection_follows_paged_sorted_filtered_race(page):
    page.set_data(history_payload())
    page.results.selectRow(0)
    page.next_page.click()
    assert page.event_details.compounds.text() == 'No event selected.'
    page.results.selectRow(4)
    assert 'Round 105 · Last' in page.event_details.event_title.text()
    assert 'Hard C3' in page.event_details.compounds.text()
    page.results.sortByColumn(0, Qt.SortOrder.DescendingOrder)
    assert page.event_details.compounds.text() == 'No event selected.'
    page.results.selectRow(0)
    assert 'Round 105 · Last' in page.event_details.event_title.text()
    page.search.setText('2026-01-01')
    assert page.event_details.compounds.text() == 'No event selected.'
    page.results.selectRow(0)
    assert 'Round 1 · First' in page.event_details.event_title.text()
    page.search.setText('no matching circuit')
    assert page.results.model().rowCount() == 0
    assert page.event_details.compounds.text() == 'No event selected.'
    assert page.event_details.tyre_details.toPlainText() == ''
    assert page.event_details.session_table.rowCount() == 0


def test_archive_availability_is_explicitly_not_event_specific(page):
    page.set_data(history_payload())
    details = page.event_details
    assert details.availability_table.item(0, 1).text() == 'NOT_VERIFIED'
    assert any('do not certify availability at the selected race' in label.text()
               for label in details.findChildren(QLabel))
    text = details.availability_details.toPlainText()
    assert 'F1-SRC-012|F1-SRC-087' in text
    assert 'No locally verified raw samples.' in text
    assert 'An index is not evidence of sample availability.' in text
    page.results.selectRow(1)
    assert details.availability_details.toPlainText() == text
    source = details.source_details.toPlainText()
    assert 'fixture-hash' in source
    assert 'Optional weather inventory not loaded.' in source
    assert 'Not connected to prediction inputs.' in source


def test_legacy_history_payload_has_explicit_metadata_fallback(page):
    payload = history_payload()
    page.set_data(payload)
    page.results.selectRow(0)
    del payload['event_metadata']
    page.set_data(payload)
    assert page.event_details.compounds.text() == 'No event selected.'
    page.results.selectRow(0)
    assert page.event_details.compounds.text() == 'No matched local tyre nomination.'
    assert page.event_details.availability_table.rowCount() == 0
    assert 'No archive availability inventory loaded.' in page.event_details.availability_details.toPlainText()
    assert 'Metadata was not supplied' in page.event_details.source_details.toPlainText()


@pytest.mark.parametrize('timing,expected', [('unknown', 'Publication timing is unknown.'),
                                           ('not_before_race_date', 'does not precede the race date.')])
def test_publication_timing_does_not_imply_forecast_eligibility(page, timing, expected):
    payload = history_payload()
    tyre = payload['event_metadata']['events']['1']['tyre_nomination']
    tyre['publication_timing'] = timing
    if timing == 'unknown':
        tyre['published_at_utc'] = None
    page.set_data(payload)
    page.results.selectRow(0)
    text = page.event_details.tyre_details.toPlainText()
    assert expected in text
    assert 'A separate forecast cutoff has not been verified.' in text
    if timing == 'unknown':
        assert 'Published (UTC): Unknown' in text


def test_switching_session_changes_source_notes_without_old_details(page):
    payload = history_payload()
    second = deepcopy(session())
    second.update(session='FP1', evidence_note='Practice-specific evidence',
                  openf1_telemetry=None, raw_car_position_telemetry=None)
    payload['event_metadata']['events']['1']['sessions'].append(second)
    page.set_data(payload)
    page.results.selectRow(0)
    page.event_details.session_table.selectRow(1)
    text = page.event_details.session_details.toPlainText()
    assert 'Session: FP1' in text
    assert 'Practice-specific evidence' in text
    assert 'OpenF1 coverage: Unknown' in text
    assert 'Local inventory fixture' not in text
