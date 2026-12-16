"""Entirely synthetic inputs, no archive required."""
import json
import sqlite3

import numpy as np
import pytest

from f1engine import fp1_replay as fp
from f1engine.data import Entry, Race


def event(year, race_id):
    grid = tuple(Entry(f'd{i:02}', 'mclaren', i+1) for i in range(22))
    results = tuple((e.driver, e.team, i, str(i), False) for i, e in enumerate(grid, 1))
    return Race(race_id, year, 1, f'{year}-03-08', 'test', 'test', grid, results)


@pytest.fixture
def db():
    con = sqlite3.connect(':memory:')
    con.executescript("""
        CREATE TABLE weekends(round, race_id, status);
        INSERT INTO weekends VALUES(1,100,'matched');
        CREATE TABLE sessions(round,session_key,kind,start_utc,end_utc,provider_name,status);
        INSERT INTO sessions VALUES
          (1,1,'FREE_PRACTICE_1','2026-03-06T10:00Z','2026-03-06T11:00Z','Practice 1','matched'),
          (1,2,'QUALIFYING','2026-03-07T15:00Z','2026-03-07T16:00Z','Qualifying','matched');
        CREATE TABLE drivers(session_key,driver_number,driver_id,payload);
        CREATE TABLE laps(session_key,driver_number,start_utc,lap_duration,sector_1,sector_2,sector_3,payload);
    """)
    for i in range(22):
        con.execute('INSERT INTO drivers VALUES (1,?,?,?)',
                    (i, f'd{i:02}', json.dumps(dict(team_name='McLaren'))))
        con.execute('INSERT INTO laps VALUES (1,?,?,?,?,?,?,?)',
                    (i, '2026-03-06T10:30Z', 80+i, 25, 25, 30+i,
                     json.dumps(dict(is_pit_out_lap=False))))
    yield con
    con.close()


def run(db):
    return fp.replay([event(2025, 99), event(2026, 100)], db)[0]


def test_frozen_rule_and_missing():
    entries = event(2026, 100).entries
    best = dict(zip(entries, [20, *range(80, 95), 140]))
    delta = fp.frozen_adjustment(entries, best)
    assert delta[[0, 16]] == pytest.approx([.225, -.225])
    assert delta[1] == pytest.approx(.15 * 7 / (1.4826 * 4))
    assert not delta[17:].any()
    with pytest.raises(ValueError):
        fp.frozen_adjustment(entries[:15], best)


def test_earliest_qualifying_and_identity(db):
    normal = run(db)
    assert normal['cutoff'] == '07 Mar 14:00 UTC'
    assert normal['fp1'] != normal['recent']
    db.executescript("""
        INSERT INTO sessions VALUES
          (1,3,'SPRINT_QUALIFYING','2026-03-06T14:00Z','2026-03-06T15:00Z','Sprint Qualifying','matched'),
          (1,4,'SPRINT_RACE','2026-03-07T10:00Z','2026-03-07T11:00Z','Sprint','matched');
        UPDATE drivers SET payload='{"team_name":"Audi"}' WHERE driver_number=1;
        UPDATE laps SET payload='{"is_pit_out_lap":true}' WHERE driver_number=2;
        UPDATE laps SET sector_2=NULL WHERE driver_number=3;
        UPDATE laps SET start_utc='2026-03-06T11:01Z' WHERE driver_number=4;
        UPDATE laps SET payload='{}' WHERE driver_number=5;
    """)
    sprint = run(db)
    assert sprint['cutoff'] == '06 Mar 13:00 UTC' and sprint['sprint']
    assert sprint['covered'] == 17 and not sprint['fallback']
    assert sprint['engine'] == normal['engine']
    assert sprint['recent'] == normal['recent']


@pytest.mark.parametrize('change', [
    'DELETE FROM laps WHERE driver_number>=16',
    'UPDATE laps SET lap_duration=90',
    "UPDATE sessions SET end_utc='2026-03-07T14:01Z' WHERE session_key=1",
    "UPDATE sessions SET start_utc='2026-03-06T10:00' WHERE session_key=1",
    "UPDATE weekends SET race_id=101",
    "UPDATE sessions SET kind='SPRINT_QUALIFYING' WHERE session_key=2",
    "UPDATE laps SET payload='broken'",
    'DROP TABLE drivers',
])
def test_exact_fallback(db, change):
    db.execute(change)
    r = run(db)
    assert r['fallback'] and r['fp1'] == r['recent'] == run(None)['fp1']


def test_blind_to_grid_and_target_results(db):
    from dataclasses import replace
    original = run(db)
    race = event(2026, 100)
    entries = tuple(Entry(e.driver, e.team, 23-e.grid) for e in reversed(race.entries))
    results = tuple((d, t, 23-i, str(23-i), False) for d, t, i, *_ in race.results)
    changed = fp.replay([event(2025, 99), replace(race, entries=entries, results=results)], db)[0]
    assert original['actual'] != changed['actual']
    for key in ('engine', 'recent', 'fp1'):
        for field in ('win', 'rank', 'podium'):
            assert original[key][field] == changed[key][field]
        assert np.isclose(sum(changed[key]['win']), 1)
        assert np.isclose(sum(changed[key]['podium']), 3)
