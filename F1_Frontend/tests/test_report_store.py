"""Portable report snapshots preserve provenance without trusting saved paths."""
from copy import deepcopy

import pytest

from app.core.state import atomic_json, read_json
from app.services.report_store import restore_reports, snapshot_reports


def forecast():
    return {
        'kind': 'forecast', 'training_through': '2025-12-01', 'samples': 512,
        'source': {'attribution': 'F1DB', 'sha256': 'fixture-source-hash',
                   'local_path': 'C:/original-machine/DATA/source.zip'},
        'request': {'date': '2026-01-01', 'stage': 'roster', 'entries': [
            {'driver': str(i), 'team': 'team', 'grid': None} for i in range(3)]},
        'limitations': ['Uncalibrated probabilities.'],
        'results': [
            {'driver': str(i), 'team': 'team', 'win': 1 / 3, 'podium': 1.,
             'expected_position': 2., 'position_probabilities': [1 / 3] * 3,
             'separate_retirement_indicator_probability': .1}
            for i in range(3)],
    }


def backtest():
    return {'kind': 'backtest', 'evaluated': 24,
            'source': {'attribution': 'F1DB', 'version': 'fixture-v1'},
            'summary': {'adaptive': {'winner_log_loss': 1., 'winner_brier': .2,
                                    'ranked_probability_score': .1, 'rank_mae': 2.,
                                    'top_pick_correct': .5}},
            'races': [{'date': '2025-03-01', 'original_detail': [1, 2, 3]}]}


def test_snapshot_and_restore_preserve_complete_reports_across_profiles(tmp_path):
    originals = {'forecast': forecast(), 'backtest': backtest()}
    paths = {}
    for kind, report in originals.items():
        paths[kind] = tmp_path / 'old-profile' / f'{kind}.json'
        atomic_json(paths[kind], report)
    snapshot = snapshot_reports(paths)
    for path in paths.values():
        path.unlink()
    restored, errors = restore_reports(snapshot, tmp_path / 'new-profile')
    assert not errors
    assert set(restored) == set(originals)
    for kind, path in restored.items():
        assert path.is_relative_to(tmp_path / 'new-profile' / 'restored')
        assert read_json(path) == originals[kind]
    assert snapshot_reports(restored) == originals


def test_restore_uses_new_paths_without_overwriting_previous_restore(tmp_path):
    original = {'forecast': forecast()}
    first, errors = restore_reports(original, tmp_path)
    assert not errors
    second, errors = restore_reports(original, tmp_path)
    assert not errors
    assert first['forecast'] != second['forecast']
    assert read_json(first['forecast']) == read_json(second['forecast']) == original['forecast']


@pytest.mark.parametrize('content', [None, 'not json', '{"kind":"forecast"}'])
def test_snapshot_refuses_missing_or_corrupt_completed_report(tmp_path, content):
    path = tmp_path / 'forecast.json'
    if content is not None:
        path.write_text(content, encoding='utf-8')
    with pytest.raises(ValueError, match='Cannot save completed forecast report'):
        snapshot_reports({'forecast': path})


def test_snapshot_refuses_nonfinite_retained_metadata(tmp_path):
    path = tmp_path / 'forecast.json'
    import json
    report = forecast()
    report['source']['bad_metadata'] = float('nan')
    path.write_text(json.dumps(report), encoding='utf-8')
    with pytest.raises(ValueError, match='Cannot save completed forecast report'):
        snapshot_reports({'forecast': path})


@pytest.mark.parametrize('invalid', [None, [], 'C:/outside/report.json'])
def test_malformed_saved_report_container_does_not_crash(tmp_path, invalid):
    restored, errors = restore_reports(invalid, tmp_path)
    assert restored == {}
    assert len(errors) == 1
    assert not (tmp_path / 'restored').exists()


def test_invalid_report_does_not_prevent_valid_sibling_restore(tmp_path):
    payload = {'forecast': {'kind': 'forecast'}, 'backtest': backtest()}
    restored, errors = restore_reports(payload, tmp_path)
    assert set(restored) == {'backtest'}
    assert read_json(restored['backtest']) == payload['backtest']
    assert len(errors) == 1 and 'forecast' in errors[0]


def test_saved_path_is_never_read_and_source_path_is_inert(tmp_path):
    outside = tmp_path / 'outside.json'
    atomic_json(outside, forecast())
    original_bytes = outside.read_bytes()
    payload = {'forecast': str(outside), '../outside': forecast(), 'backtest': backtest()}
    restored, errors = restore_reports(payload, tmp_path / 'profile')
    assert set(restored) == {'backtest'}
    assert len(errors) == 2
    assert outside.read_bytes() == original_bytes
    assert all(path.is_relative_to(tmp_path / 'profile' / 'restored') for path in restored.values())


def test_restore_write_failure_is_reported_without_losing_other_report(tmp_path, monkeypatch):
    from app.services import report_store
    real_atomic_json = report_store.atomic_json

    def fail_forecast(path, report):
        if report['kind'] == 'forecast':
            raise OSError('Test disk failure')
        real_atomic_json(path, report)

    monkeypatch.setattr(report_store, 'atomic_json', fail_forecast)
    restored, errors = restore_reports({'forecast': forecast(), 'backtest': backtest()}, tmp_path)
    assert set(restored) == {'backtest'}
    assert len(errors) == 1 and 'Test disk failure' in errors[0]


def test_snapshot_rejects_unknown_kinds(tmp_path):
    with pytest.raises(ValueError, match='unsupported report kind'):
        snapshot_reports({'history': tmp_path / 'history.json'})


def test_empty_reports_require_no_files(tmp_path):
    assert snapshot_reports({}) == {}
    assert restore_reports({}, tmp_path) == ({}, [])
    assert not (tmp_path / 'restored').exists()


def test_restore_does_not_mutate_embedded_reports(tmp_path):
    payload = {'forecast': forecast(), 'backtest': backtest()}
    before = deepcopy(payload)
    restored, errors = restore_reports(payload, tmp_path)
    assert not errors and len(restored) == 2
    assert payload == before
