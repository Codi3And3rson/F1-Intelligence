"""Optional references join exact events and preserve evidence boundaries."""
import csv
import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest
from app.services.event_metadata import (load_event_metadata, TYRES, TYRE_RECEIPT,
    COVERAGE, AVAILABILITY, COVERAGE_COLUMNS, AVAILABILITY_COLUMNS)

RACES = [[1150, 2026, 1, '2026-03-08', 'melbourne', 'melbourne-2'],
         [1000, 2020, 3, '2020-07-19', 'hungaroring', 'hungaroring-1']]


def write_json(root, path, obj):
    destination = root / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(obj), encoding='utf-8')


def write_csv(root, path, columns, rows):
    destination = root / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader(); writer.writerows(rows)


def tyre():
    return dict(season=2026, round=1, event='Australia', event_key='1150', circuit_id='melbourne',
                hard='C3', medium='C4', soft='C5', source_url='https://example.test/pirelli',
                published_at_utc='2025-12-15T14:26:00+00:00', published_local='2025-12-15T15:26',
                publisher_timezone='Europe/Amsterdam')


def session():
    return dict(event_category='Grand Prix', event_key='1150', year='2026', round='1',
                race_date='2026-03-08', circuit_id='melbourne', circuit_layout_id='melbourne-2',
                session='Race', acquisition_status='results_present', f1db_result_rows='22',
                jolpica_entry_rows='0', jolpica_nondeleted_lap_rows='', fia_files_indexed='16',
                fia_files_saved_verified='0', openf1_telemetry='indexed_session_only')


def build(root, nominations=None, sessions=None):
    write_json(root, TYRES, {'nominations': [tyre()] if nominations is None else nominations,
                             'scope': 'Supplier declarations only.'})
    raw = (root / TYRES).read_bytes()
    write_json(root, TYRE_RECEIPT, [dict(source_id='F1-SRC-043', local_path=TYRES, status='VERIFIED',
        bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(), license='Factual reference',
        retrieved_at_utc='2026-12-10T15:00:00+00:00')])
    write_csv(root, COVERAGE, [*COVERAGE_COLUMNS, 'openf1_telemetry'], [session()] if sessions is None else sessions)
    write_csv(root, AVAILABILITY, AVAILABILITY_COLUMNS, [dict(future_use='Telemetry',
        current_evidence_state='NOT_VERIFIED', locally_verified_basis='Catalog only', source_ids='F1-SRC-012',
        outstanding_gap='Raw samples missing', cutoff_or_usage_caution='Index is not a payload')])


def test_exact_join_provenance_and_read_only_sources(tmp_path):
    build(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result = load_event_metadata(tmp_path, RACES)
    assert not result['diagnostics']
    event = result['events']['1150']
    assert event['tyre_nomination']['hard'] == 'C3'
    assert event['tyre_nomination']['race_date'] == '2026-03-08'
    assert event['tyre_nomination']['race_date_in_source'] is False
    assert event['tyre_nomination']['publication_timing'] == 'recorded_before_race_date'
    assert event['sessions'][0]['jolpica_entry_rows'] == 0
    assert event['sessions'][0]['jolpica_nondeleted_lap_rows'] is None
    assert event['sessions'][0]['openf1_telemetry'] == 'indexed_session_only'
    assert result['events']['1000']['tyre_nomination'] is None
    assert result['events']['1000']['coverage_status'] == 'not_indexed'
    assert result['sources']['tyres']['status'] == 'verified'
    assert result['sources']['coverage']['status'] == 'loaded'
    assert 'Archive-wide' in result['sources']['availability']['scope']
    assert result['availability'][0]['current_evidence_state'] == 'NOT_VERIFIED'
    assert {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()} == before


@pytest.mark.parametrize('field,value', [('event_key','9999'), ('season',2025), ('round',2),
                                        ('circuit_id','other'), ('race_date','2026-03-09')])
def test_nomination_identity_mismatch_is_never_attached(tmp_path, field, value):
    row = tyre(); row[field] = value
    build(tmp_path, nominations=[row])
    result = load_event_metadata(tmp_path, RACES)
    assert result['events']['1150']['tyre_nomination'] is None
    assert result['diagnostics']
    assert result['events']['1150']['sessions']


@pytest.mark.parametrize('field,value', [('year','2025'), ('round','2'), ('race_date','2026-03-09'),
                                        ('circuit_id','other'), ('circuit_layout_id','other')])
def test_session_requires_exact_identity(tmp_path, field, value):
    row = session(); row[field] = value
    build(tmp_path, sessions=[row])
    result = load_event_metadata(tmp_path, RACES)
    assert result['events']['1150']['sessions'] == []
    assert result['diagnostics']


def test_receipt_hash_failure_does_not_hide_valid_coverage(tmp_path):
    build(tmp_path)
    with (tmp_path / TYRES).open('a') as f:
        f.write(' ')
    result = load_event_metadata(tmp_path, RACES)
    assert result['sources']['tyres']['status'] == 'invalid'
    assert result['events']['1150']['tyre_nomination'] is None
    assert result['events']['1150']['sessions']
    assert any('size/hash' in notice for notice in result['diagnostics'])


def test_duplicate_records_are_ambiguous(tmp_path):
    build(tmp_path, nominations=[tyre(),tyre()], sessions=[session(),session()])
    result = load_event_metadata(tmp_path, RACES)
    assert result['events']['1150']['tyre_nomination'] is None
    assert result['events']['1150']['sessions'] == []
    assert sum('duplicate' in notice for notice in result['diagnostics']) == 2


def test_missing_sources_leave_unknown_availability(tmp_path):
    result = load_event_metadata(tmp_path, RACES)
    assert result['events']['1150']['coverage_status'] == 'unavailable'
    assert result['events']['1150']['sessions'] == []
    assert result['availability'] == []
    assert all(source['status'] == 'missing' for source in result['sources'].values())
    assert len(result['diagnostics']) == 3


def test_corrupt_inventory_and_invalid_rows_are_nonfatal(tmp_path):
    row = session(); row['f1db_result_rows'] = '-1'
    build(tmp_path, sessions=[row])
    result = load_event_metadata(tmp_path, RACES)
    assert not result['events']['1150']['sessions']
    assert result['events']['1150']['tyre_nomination']
    (tmp_path / COVERAGE).write_bytes(b'\xff')
    result = load_event_metadata(tmp_path, RACES)
    assert result['sources']['coverage']['status'] == 'invalid'
    assert result['events']['1150']['coverage_status'] == 'unavailable'


@pytest.mark.parametrize('published,timing', [(None,'unknown'),
    ('2026-03-08T01:00:00+00:00','not_before_race_date'),
    ('2026-03-07T23:00:00-04:00','not_before_race_date')])
def test_publication_day_is_not_forecast_eligibility(tmp_path, published, timing):
    row = tyre(); row['published_at_utc'] = published
    build(tmp_path, nominations=[row])
    result = load_event_metadata(tmp_path, RACES)
    assert result['events']['1150']['tyre_nomination']['publication_timing'] == timing
    assert 'forecast-cutoff' in result['scope']


def test_cancelled_and_testing_rows_are_not_attached_to_held_event(tmp_path):
    cancelled = session(); cancelled['event_category'] = 'Cancelled GP'
    testing = session(); testing['event_category'] = 'Testing'
    build(tmp_path, sessions=[cancelled,testing])
    assert load_event_metadata(tmp_path, RACES)['events']['1150']['sessions'] == []
