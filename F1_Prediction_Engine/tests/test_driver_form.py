import sqlite3

import pytest

from f1engine.data import Entry, Race
from f1engine.driver_form import cards, qualifying_pairs, retire_kind


def test_uses_deepest_shared_segment_and_symmetric_gap():
    a,b=qualifying_pairs([('a','team',3,80000,78000,77700),
                          ('b','team',12,80200,79000,None)])
    assert (a.teammate,a.segment,a.finish_ahead)==('b',2,True)
    assert a.gap_pct==pytest.approx(200*1000/157000)
    assert b.gap_pct == -a.gap_pct and b.finish_ahead is False


def test_unmatched_and_missing_times_stay_missing():
    assert not qualifying_pairs([('a','team1',1,80000,None,None),('b','team2',2,80000,None,None)])
    a,b=qualifying_pairs([('a','team',1,80000,None,None),('b','team',2,None,80200,None)])
    assert a.finish_ahead and a.gap_pct is None and b.segment is None


def test_missing_or_duplicate_teammates_do_not_create_fake_pairs():
    assert not qualifying_pairs([('a','team',1,80000,None,None),('a','team',2,80200,None,None)])
    assert not qualifying_pairs([('a','team',1,80000,None,None),('b','team',2,80200,None,None),
                                 ('c','team',3,81000,None,None)])


@pytest.mark.parametrize('status,reason,kind', [('DNS','Engine','non_start'),
    ('DNF','Engine','mechanical_label'),('DNF','Collision','incident_label'),
    ('DNF',None,'other_or_unknown_retirement'),('14','Handling','other_or_unknown_retirement'),
    ('4',None,'no_retirement_recorded'),('NC',None,'unresolved_status')])
def test_retirement_labels(status,reason,kind):
    assert retire_kind(status,reason)==kind


def test_cards_preserve_callup_transfer_pit_lane_and_classified_retiree():
    c=sqlite3.connect(':memory:')
    c.executescript("""CREATE TABLE driver(id,name);
    INSERT INTO driver VALUES ('a','A'),('b','B'),('reserve','Reserve');
    CREATE TABLE race(id,round,date,year);
    INSERT INTO race VALUES (1,1,'2026-03-08',2026),(2,2,'2026-03-15',2026);
    CREATE TABLE race_data(race_id,type,driver_id,constructor_id,position_text,position_number,
        race_reason_retired,race_laps,position_display_order);
    INSERT INTO race_data VALUES
       (1,'RACE_RESULT','a','team1','2',2,NULL,55,2),
       (1,'STARTING_GRID_POSITION','a','team1','PL',NULL,NULL,NULL,3),
       (1,'RACE_RESULT','b','team1','3',3,'Engine',50,3),
       (2,'RACE_RESULT','a','team2','1',1,NULL,55,1),
       (2,'STARTING_GRID_POSITION','a','team2','2',2,NULL,NULL,2),
       (2,'FREE_PRACTICE_1_RESULT','reserve','team2','10',10,NULL,NULL,10);
    """)
    c.execute("ALTER TABLE race_data ADD COLUMN race_points")
    rows,reserves=cards(c,{})
    a,b=rows
    assert [x['constructor_id'] for x in a['assignments']]==['team1','team2']
    assert a['events'][0]['grid_status']=='pit_lane'
    assert a['events'][0]['positions_gained'] is None
    assert a['events'][1]['positions_gained']==1
    assert a['race_teammate_decisions']==0
    assert b['disposition']=={'mechanical_label':1} and b['starts']==1
    assert reserves[0]['driver_id']=='reserve'

def test_unclassified_qualifier_with_time_cannot_create_timed_feature():
    a,b=qualifying_pairs([('a','team',None,80000,None,None),('b','team',2,80200,None,None)])
    assert all(x.finish_ahead is None and x.gap_pct is None for x in (a,b))


def fixture_history():
    races, history = [], {}
    for i in range(1,10):
        day = f'2025-03-{i:02}'
        team = 'second' if i in (7,8) else 'first'
        entries = (Entry('a',team,1),Entry('b','first',2),Entry('c','second',3))
        results = tuple((e.driver,e.team,j,str(j),False) for j,e in enumerate(entries,1))
        races.append(Race(i,2025,i,day,'test',None,entries,results))
        for e in entries:
            peer = next((x for x in entries if x.team==e.team and x.driver!=e.driver),None)
            history[i,e.driver] = dict(race_id=i,date=day,constructor_id=e.team,started=True,
                race_teammate_comparable=bool(peer),race_teammate=peer.driver if peer else None,
                race_teammate_ahead=e.driver=='a' if peer else None)
    return races, history


@pytest.mark.parametrize('changed',[5,8])
def test_target_and_future_results_cannot_change_snapshot(changed):
    from dataclasses import replace
    from f1engine.form_replay import replay
    races, history = fixture_history()
    before, _ = replay(races,history,samples=256)
    race = races[changed-1]
    swapped = tuple((d,t,3-pos,str(3-pos),False) if pos<3 else (d,t,pos,status,flag)
                    for d,t,pos,status,flag in race.results)
    races[changed-1] = replace(race,results=swapped)
    history[changed,'a']['race_teammate_ahead'] = False
    after, _ = replay(races,history,samples=256)
    assert before[:changed-1] == after[:changed-1]
    assert before[changed-1] != after[changed-1]


def test_transfer_return_rookie_and_shrinkage():
    from f1engine.form_replay import replay
    races, history = fixture_history()
    snapshots, result = replay(races,history,samples=256)
    first, established, transfer, next_start, returned = [snapshots[i-2]['drivers'][0] for i in (2,6,7,8,9)]
    assert first['cohort']=='rookie' and first['offset']==pytest.approx(.1/9)
    assert established['cohort']=='established' and established['offset']>first['offset']
    assert transfer['cohort']=='transfer' and transfer['offset']==0 and transfer['n']==0
    assert next_start['n']==1 and next_start['evidence'][0]['teammate_id']=='c'
    assert returned['n']==0 and returned['stint_starts']==0
    assert result['summary']['winner_n']==8


def test_grid_order_and_slots_are_irrelevant():
    from dataclasses import replace
    from f1engine.form_replay import replay
    races, history = fixture_history()
    changed = [replace(r,entries=tuple(Entry(e.driver,e.team,None,'pit_lane') for e in reversed(r.entries)))
               for r in races]
    assert replay(races,history,samples=256)==replay(changed,history,samples=256)


def test_cutoff_and_no_sample():
    from f1engine.form_replay import snapshot
    from f1engine.model import RatingModel
    races,history=fixture_history()
    snap=snapshot(races[0],RatingModel(),{})
    assert snap['drivers'][0]['coverage']=='debut' and snap['drivers'][0]['offset']==0
    with pytest.raises(ValueError,match='future'):
        snapshot(races[0],RatingModel(),{'a':[history[1,'a']]})


def test_missing_points_and_classified_retirement_overlap():
    from f1engine.driver_form import window
    rows = [dict(race_id=i,started=True,race_points=None,classified_position=12,
                 disposition='mechanical_label') for i in range(1,7)]
    rows.insert(4,dict(race_id=10,started=False))
    w = window(rows,5,set())
    assert w['starts']['race_ids']==[2,3,4,5,6] and w['non_starts']['race_ids']==[10]
    assert w['median_finish']['value']==12 and w['retirements']['value']==5
    assert w['points_per_start']['value'] is None
    assert window(rows,5,set(range(1,7)))['points_per_start']['value']==0


def test_missing_target_grid_does_not_change_replay():
    from dataclasses import replace
    from f1engine.form_replay import replay
    races, history = fixture_history()
    stripped = [replace(r,entries=()) for r in races]
    assert replay(stripped, history, samples=256) == replay(races, history, samples=256)
