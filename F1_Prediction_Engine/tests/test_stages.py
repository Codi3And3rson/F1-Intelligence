"""Generated inputs, no external files or historical laps."""
import json

import numpy as np
import pytest

from f1engine import stages as s
from f1engine import fp1_replay as fp
from f1engine.data import Entry
from test_fp1_replay import event


def test_segment_reference_and_unclassified():
    entries = event(2026, 100).entries
    rows = {(e.driver, e.team): t for e, t in zip(entries, [
        (1, 100000, 80000, None), (2, 101000, 81600, None),
        (None, 70000, None, None)])}
    signal, n = fp.qualifying_signal(entries, rows)
    assert n == 2 and signal[:3] == pytest.approx([.75, -.75, 0])
    with pytest.raises(ValueError):
        fp.qualifying_signal(entries, {})


def test_stage_separation():
    race = event(2026, 100)
    times = {(e.driver, e.team): (e.grid, 80000 + e.grid*100, None, None)
             for e in race.entries}
    def replay(grid, q):
        from dataclasses import replace
        return fp.replay([event(2025, 99), replace(race, entries=grid)], None, {100:q})[0]
    normal = replay(race.entries, times)
    changed = replay(tuple(Entry(e.driver, e.team, 23-e.grid) for e in race.entries), times)
    assert changed['pace'] == normal['pace'] and changed['final_grid'] != normal['final_grid']
    altered = replay(race.entries, dict(zip(times, reversed(list(times.values())))))
    assert altered['pace'] != normal['pace'] and altered['final_grid'] == normal['final_grid']
    assert altered['fp1'] == normal['recent']


def test_missing_parent(tmp_path):
    path = tmp_path/'manifest.json'
    path.write_text('{"event_id": 100}')
    for mode in ('fp1', 'pace', 'final_grid'):
        with pytest.raises(FileNotFoundError):
            s.forecast(tmp_path, path, mode)


@pytest.fixture(params=[True, False])
def weekend(request, tmp_path, monkeypatch):
    event_info = dict(event_id=100, name='Test', year=2027, fp1_start_utc='2027-03-05T10:00Z',
                      race_start_utc='2027-03-07T12:00Z')
    schedule = dict(event_info, sprint=request.param, qualifying_start_utc='2027-03-06T14:00Z',
                    sprint_qualifying_start_utc='2027-03-05T14:00Z' if request.param else None,
                    fp1_end_utc='2027-03-05T11:00Z', fp1_session_key=10)
    entries = tuple(Entry(e.driver, e.team) for e in event(2026, 100).entries)
    model = s.RatingModel()
    model.update(event(2026, 99))
    model.advance(2027)
    base = s.baseline(entries, model, 'recent', 142, 8192, False)
    parent = dict(event=event_info, digest='test', seed=142)
    monkeypatch.setattr(s, 'load_parent', lambda *_: (parent, entries, model, base))
    field = [dict(driver=e.driver, team=e.team) for e in entries]
    laps = [dict(e, start_utc='2027-03-05T10:10Z', pit_out=False, sector_1=30, sector_2=30,
                 sector_3=20+i, lap_duration=80+i) for i, e in enumerate(field)]
    packets = dict(schedule=schedule, fp1=dict(event_id=100, session_key=10,
                   kind='FREE_PRACTICE_1', laps=laps),
                   pace=dict(event_id=100, kind='QUALIFYING_RESULT',
                             entries=[dict(e, position=i+1, q1_ms=90000-i*100, q2_ms=None,
                                           q3_ms=None) for i, e in enumerate(field)]),
                   final_grid=dict(event_id=100, kind='FINAL_GRID',
                                   entries=[dict(e, grid=22-i) for i, e in enumerate(field)]))
    manifest = tmp_path/'inputs.json'
    manifest.write_text(json.dumps(dict(event_id=100, **{k:k+'.desc' for k in packets})))

    def run(mode, time, pub='2027-03-05T11:20Z'):
        for k, data in packets.items():
            t = {'schedule':'2027-03-02T10:00Z','fp1':pub}.get(k, '2027-03-06T15:10Z')
            path = tmp_path/k
            path.write_text(json.dumps(data))
            evidence = tmp_path/(k+'.evidence')
            fields = dict(source_url='fixture', revision='test', published_at_utc=t)
            evidence.write_text(json.dumps(dict(fields, subject_sha256=s.sha256(path),
                                                 publication_basis='test', permission_basis='test')))
            availability = dict(status='verified', reviewed_by='test', reviewed_at_utc=t,
                                evidence_path=evidence.name, evidence_sha256=s.sha256(evidence))
            (tmp_path/(k+'.desc')).write_text(json.dumps(dict(fields, availability=availability,
                      path=k, sha256=s.sha256(path), received_at_utc=t)))
        return s.forecast(tmp_path, manifest, mode, clock=lambda:s.core.instant(time))
    return run, packets, base


def test_clock_and_fallback(weekend):
    run, packets, base = weekend
    pre = run('fp1', '2027-03-05T12:00Z')
    assert pre['practice'] == 'applied'
    post = '2027-03-06T16:00Z'
    late = run('fp1', post)
    assert late['practice'] == 'fallback'
    assert np.array_equal([r['position_probabilities'] for r in late['results']], base)
    for key in ('pace', 'final_grid'):
        assert run(key, post)['practice'] == 'applied'
        assert run(key, post, '2027-03-06T13:01Z')['practice'] == 'fallback'
        with pytest.raises(ValueError):
            run(key, '2027-03-07T12:00Z')
    packets['pace']['kind'] = 'SPRINT_QUALIFYING'
    with pytest.raises(ValueError):
        run('pace', post)
    packets['final_grid']['entries'][0]['grid'] = None
    with pytest.raises(ValueError):
        run('final_grid', post)
    packets['fp1']['laps'] = []
    assert run('fp1', '2027-03-05T12:00Z')['practice'] == 'fallback'


def test_real_gate_rejects_exclusion_tampering_and_late_run(tmp_path):
    """Exercise the on-disk verifier without monkeypatching the parent."""
    core = s.core

    def save(name, data):
        data['digest'] = core.digest(data)
        (tmp_path/name).write_text(json.dumps(data))

    protocol = dict(kind='prospective_protocol', stage='PRE_WEEKEND', season=2027,
                    methods=list(core.METHODS), scale=core.SCALE, samples=core.SAMPLES,
                    config=core.CONFIG, created_utc='2027-01-01T00:00Z')
    save('protocol.json', protocol)
    (tmp_path/'forecasts').mkdir()
    event_info = dict(event_id=100, name='Test', year=2027, fp1_start_utc='2027-03-05T10:00Z',
                      race_start_utc='2027-03-07T12:00Z')
    path = 'forecasts/a.json'
    run = dict(event=event_info, protocol_digest=protocol['digest'], status='excluded')
    save(path, run)
    now = core.instant('2027-03-05T12:00Z')
    with pytest.raises(ValueError, match='No eligible'):
        s.load_parent(tmp_path, 100, now)
    run['status'] = 'eligible'
    (tmp_path/path).write_text(json.dumps(run))
    with pytest.raises(ValueError, match='integrity'):
        s.load_parent(tmp_path, 100, now)
    run.update(started_at_utc='2027-03-04T09:00Z', completed_at_utc='2027-03-04T10:00:01Z')
    save(path, run)
    with pytest.raises(ValueError, match='Late'):
        s.load_parent(tmp_path, 100, now)
