"""Offline driver form cards and isolated teammate race replay."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from statistics import median
import csv
import json
import sqlite3

from .form_replay import replay
from .seat_changes import attach_timeline

from .data import load_races, read_source, sha256

VERSION = 'v2026.23.0'
WINDOW = 8
MECHANICAL = {'Mechanical', 'Fuel system', 'Engine', 'Hydraulics', 'Coolant leak',
              'Battery', 'Electrical', 'Overheating', 'Gearbox', 'Suspension', 'Brakes',
              'Safety switch', 'Water pressure', 'Power loss', 'Clutch', 'Transmission',
              'Wheel nut', 'Broken seat'}
INCIDENT = {'Accident', 'Collision', 'Collision damage', 'Spun off'}
NON_START = {'DNS', 'DNQ', 'DNPQ', 'WD', 'WTH', 'EX'}
QUAL_SQL = """SELECT d.race_id,d.driver_id,d.constructor_id,d.position_number,
       d.qualifying_q1_millis,d.qualifying_q2_millis,d.qualifying_q3_millis
       FROM race_data d JOIN race r ON r.id=d.race_id
       WHERE d.type='QUALIFYING_RESULT' AND r.year>=2014"""

@dataclass(frozen=True)
class Pair:
    driver: str
    teammate: str
    team: str
    finish_ahead: bool | None
    segment: int | None
    gap_pct: float | None


def qualifying_pairs(rows):
    """Require exactly two distinct same-constructor entrants; compare deepest shared segment."""
    teams = defaultdict(list)
    for row in rows:
        teams[row[1]].append(row)
    result = []
    for team, pair in teams.items():
        if len(pair) != 2 or pair[0][0] == pair[1][0]:
            continue
        a, b = pair
        rank = a[2] < b[2] if all(type(r[2]) is int and r[2] > 0 for r in pair) and a[2] != b[2] else None
        shared = [i for i in (3, 4, 5) if all(type(r[i]) is int and r[i] > 0 for r in pair)]
        i = shared[-1] if shared and rank is not None else None
        gap = 200 * (b[i] - a[i]) / (a[i] + b[i]) if i is not None else None
        result.extend((Pair(a[0], b[0], team, rank, i-2 if i is not None else None, gap),
                       Pair(b[0], a[0], team, not rank if rank is not None else None,
                            i-2 if i is not None else None, -gap if gap is not None else None)))
    return result


def several(values):
    return median(values) if values else None


def retire_kind(status, reason):
    if status in NON_START:
        return 'non_start'
    if reason in MECHANICAL:
        return 'mechanical_label'
    if reason in INCIDENT:
        return 'incident_label'
    if reason or status == 'DNF':
        return 'other_or_unknown_retirement'
    return 'no_retirement_recorded' if status.isdigit() else 'unresolved_status'


def race_events(con, pairs, year=2026):
    results = con.execute("""SELECT r.id,r.round,r.date,d.driver_id,d.constructor_id,d.position_text,
        d.position_number,d.race_reason_retired,d.race_laps,g.position_number,g.position_text,d.race_points
        FROM race r JOIN race_data d ON d.race_id=r.id AND d.type='RACE_RESULT'
        LEFT JOIN race_data g ON g.race_id=d.race_id AND g.type='STARTING_GRID_POSITION'
            AND g.driver_id=d.driver_id AND g.constructor_id=d.constructor_id
        WHERE r.year=? ORDER BY r.date,r.id,d.position_display_order""", (year,)).fetchall()
    by_driver, team_events = defaultdict(list), defaultdict(list)
    for race, rnd, day, driver, team, status, pos, reason, laps, grid, gs, points in results:
        if any(x['race_id'] == race for x in by_driver[driver]):
            raise ValueError(f'Duplicate driver/race: {driver}, {race}')
        kind = retire_kind(status, reason)
        # A documented non-start overrides all other fields. Preserve unknowns.
        start = False if kind == 'non_start' else True if (laps and laps > 0) or status == 'DNF' else None
        q = next((q for q in pairs.get(race, ()) if q.driver == driver and q.team == team), None)
        delta = grid - pos if start and kind == 'no_retirement_recorded' and pos and grid and gs != 'PL' else None
        record = dict(race_id=race,round=rnd,date=day,driver_id=driver,constructor_id=team,
                      started=start,race_points=points,status=status,classified_position=pos,laps=laps,
                      retirement_reason=reason,disposition=kind,numbered_grid=grid if gs != 'PL' else None,
                      grid_status='pit_lane' if gs == 'PL' else 'numbered' if grid else 'unknown',
                      positions_gained=delta,qualifying_teammate=q.teammate if q else None,
                      qualifying_ahead=q.finish_ahead if q else None,qualifying_comparison_segment=q.segment if q else None,
                      qualifying_faster_pct=q.gap_pct if q else None)
        by_driver[driver].append(record)
        team_events[(race,team)].append(record)
    for group in team_events.values():
        for row in group:
            peers = [x for x in group if x is not row]
            clean = len(peers) == 1 and all(x['disposition'] == 'no_retirement_recorded' and
                         x['started'] is True and x['classified_position'] for x in [row,*peers]) and (
                         row['classified_position'] != peers[0]['classified_position'])
            row['race_teammate'] = peers[0]['driver_id'] if len(peers) == 1 else None
            row['race_teammate_comparable'] = bool(clean)
            row['race_teammate_ahead'] = (row['classified_position'] < peers[0]['classified_position']) if clean else None
    return by_driver


def cards(con, pairs, year=2026):
    names = dict(con.execute('SELECT id,name FROM driver'))
    by_driver = race_events(con, pairs, year)
    output=[]
    for driver, history in sorted(by_driver.items()):
        recent=history[-WINDOW:]
        ranks=[x['qualifying_ahead'] for x in history if x['qualifying_ahead'] is not None]
        gaps=[x['qualifying_faster_pct'] for x in history if x['qualifying_faster_pct'] is not None]
        recent_gaps=[x['qualifying_faster_pct'] for x in recent if x['qualifying_faster_pct'] is not None]
        race_pairs=[x['race_teammate_ahead'] for x in history if x['race_teammate_comparable']]
        gains=[x['positions_gained'] for x in history if x['positions_gained'] is not None]
        output.append(dict(driver_id=driver,name=names[driver],result_entries=len(history),
            starts=sum(x['started'] is True for x in history),uncertain_starts=sum(x['started'] is None for x in history),
            first_entry_date=history[0]['date'],last_entry_date=history[-1]['date'],
            qualifying_ahead=sum(ranks),qualifying_decisions=len(ranks),qualifying_timed_pairs=len(gaps),
            qualifying_median_faster_pct=several(gaps),recent_timed_pairs=len(recent_gaps),
            recent_qualifying_median_faster_pct=several(recent_gaps),race_ahead=sum(race_pairs),
            race_teammate_decisions=len(race_pairs),recent_median_classified_finish=several([
                x['classified_position'] for x in recent if x['disposition']=='no_retirement_recorded' and x['classified_position']]),
            median_positions_gained=several(gains),numbered_gain_samples=len(gains),
            disposition=dict(Counter(x['disposition'] for x in history)),events=history))
    return enrich(con, output, year)


RETIREMENTS = ('mechanical_label', 'incident_label', 'other_or_unknown_retirement')


def sample(rows, value):
    return dict(value=value, n=len(rows), race_ids=[r['race_id'] for r in rows])


def count(rows):
    return sample(rows, len(rows))


def window(history, limit, complete):
    starts = [r for r in history if r['started'] is True]
    span = history[history.index(starts[-limit]):] if limit and len(starts) >= limit else history
    runs = [r for r in span if r['started'] is True]
    classified = [r for r in runs if r['classified_position'] is not None]
    points = [r for r in runs if r['race_points'] is not None or r['race_id'] in complete]
    rate = (sum(r['race_points'] or 0 for r in points) / len(runs)
            if runs and len(points) == len(runs) else None)
    return dict(entries=count(span), starts=count(runs),
                non_starts=count([r for r in span if r['started'] is False]),
                uncertain=count([r for r in span if r['started'] is None]),
                classified=count(classified),
                median_finish=sample(classified, several([r['classified_position'] for r in classified])),
                points_per_start=sample(points, rate),
                retirements=count([r for r in runs if r['disposition'] in RETIREMENTS]),
                **{kind:count([r for r in runs if r['disposition'] == kind])
                   for kind in (*RETIREMENTS, 'unresolved_status')})


def comparisons(history):
    groups = defaultdict(lambda: defaultdict(list))
    for row in history:
        for session, field in [('qualifying', 'qualifying_teammate'), ('race', 'race_teammate')]:
            if row[field]:
                groups[row['constructor_id'], row[field]][session].append(row)
    for (team, peer), rows in groups.items():
        q = [r for r in rows['qualifying'] if r['qualifying_ahead'] is not None]
        timed = [r for r in q if r['qualifying_faster_pct'] is not None]
        race = [r for r in rows['race'] if r['race_teammate_comparable']]
        yield dict(constructor_id=team, teammate_id=peer,
                   qualifying=sample(q, sum(r['qualifying_ahead'] for r in q) if q else None),
                   gap=sample(timed, several([r['qualifying_faster_pct'] for r in timed])),
                   race=sample(race, sum(r['race_teammate_ahead'] for r in race) if race else None))


def enrich(con, output, year):
    awards = defaultdict(list)
    lineups = defaultdict(lambda: defaultdict(list))
    active = {card['driver_id'] for card in output}
    entered = set()
    for card in output:
        for row in card['events']:
            team, rnd = row['constructor_id'], row['round']
            lineups[team][rnd].append(row)
            entered.add((row['driver_id'], row['race_id']))
            if row['race_points'] is not None:
                awards[row['race_id']].append((row['classified_position'], row['race_points']))
    schedule = list(enumerate([25,18,15,12,10,8,6,4,2,1], 1))
    complete = {rid for rid, values in awards.items() if all(p for p,_ in values) and sorted(values) == schedule}
    practices = defaultdict(list)
    for driver, team, rid, rnd, name in con.execute("""SELECT DISTINCT d.driver_id,d.constructor_id,r.id,r.round,p.name
            FROM race_data d JOIN race r ON r.id=d.race_id JOIN driver p ON p.id=d.driver_id
            WHERE r.year=? AND d.type IN ('FREE_PRACTICE_1_RESULT','FREE_PRACTICE_2_RESULT','FREE_PRACTICE_3_RESULT')
            ORDER BY d.driver_id,d.constructor_id,r.round""", (year,)):
        if (driver, rid) not in entered:
            practices[driver].append(dict(driver_id=driver, name=name, constructor_id=team, race_id=rid, round=rnd))
    for card in output:
        history = card['events']
        for event in history:
            event['points_allocation_verified'] = event['race_id'] in complete
        spells = []
        for r in history:
            if (not spells or spells[-1][-1]['constructor_id'] != r['constructor_id']
                    or spells[-1][-1]['round'] + 1 != r['round']):
                spells.append([])
            spells[-1].append(r)
        card['assignments'] = []
        for stint in spells:
            runs = [r for r in stint if r['started'] is True]
            card['assignments'].append(dict(constructor_id=stint[0]['constructor_id'],
                first_round=stint[0]['round'], last_round=stint[-1]['round'],
                starts=len(runs), start_sample=count(runs), entries=count(stint)))
        card['lineups'] = []
        for team in dict.fromkeys(r['constructor_id'] for r in history):
            for rnd, rows in sorted(lineups[team].items()):
                ids = sorted(r['driver_id'] for r in rows)
                changes = card['lineups']
                if (not changes or changes[-1]['constructor_id'] != team or changes[-1]['drivers'] != ids
                        or changes[-1]['last_round'] + 1 != rnd):
                    changes.append(dict(constructor_id=team, first_round=rnd, drivers=ids, race_ids=[], n=0))
                changes[-1]['last_round'] = rnd
                changes[-1]['race_ids'].append(rows[0]['race_id'])
                changes[-1]['n'] += 1
        card['lineups'].sort(key=lambda x:x['first_round'])
        card['practice_only_events'] = practices[card['driver_id']]
        card['windows'] = {key:window(history, limit, complete) for key, limit in
                           [('last_5', 5), ('last_10', 10), ('season', None)]}
        card['comparisons'] = list(comparisons(history))
        card['samples'] = {field:count([r for r in history if r[field] is not None])
                           for field in ('positions_gained','qualifying_ahead','qualifying_faster_pct','race_teammate_ahead')}
        card['samples']['recent_gap'] = count([r for r in history[-WINDOW:] if r['qualifying_faster_pct'] is not None])
        card['samples']['recent_finish'] = count([r for r in history[-WINDOW:] if
            r['classified_position'] and r['disposition']=='no_retirement_recorded'])
        card['samples']['disposition'] = {kind:count([r for r in history if r['disposition']==kind])
                                          for kind in card['disposition']}
        card['samples']['latest_team'] = count([r for r in history if r['started'] is True and
                                                r['constructor_id']==history[-1]['constructor_id']])
    reserves = []
    for driver, rows in practices.items():
        if driver not in active:
            for team in dict.fromkeys(r['constructor_id'] for r in rows):
                events = [r for r in rows if r['constructor_id']==team]
                reserves.append(dict(driver_id=driver, name=rows[0]['name'], constructor_id=team,
                                     practice_weekends=len(events), events=events, sample=count(events)))
    return output, reserves




def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--data-root',type=Path,required=True)
    p.add_argument('--cache',type=Path,required=True,help='Existing verified SQLite cache directory')
    p.add_argument('--out',type=Path,required=True,help='New empty output directory')
    p.add_argument('--cards-only', action='store_true', help='Write display JSON only, without any replay')
    args=p.parse_args()
    if args.out.exists() and any(args.out.iterdir()): p.error('Output must be empty')
    expected = '07ab1ff7725546e0dccb656f374ba4503ec27d66ed4d257d377866a240d993bc'
    cached = args.cache / (expected + '.sqlite')
    if not cached.is_file() or sha256(cached) != '45f41354d72c24060daf6160c18c924e21a5cb074977778b26de25c53069b836':
        p.error('Existing verified v2026.23.0 cache required')
    db, source=read_source(args.data_root,args.cache,VERSION)
    if source['sha256'] != expected:
        p.error('Unexpected archive digest')
    with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as con:
        by_race=defaultdict(list)
        for race,*row in con.execute(QUAL_SQL):
            by_race[race].append(row)
        pairs={race:qualifying_pairs(rows) for race,rows in by_race.items()}
        driver_cards,practice_only=cards(con,pairs)
        attach_timeline(con,driver_cards)
        if not args.cards_only:
            # Independent of the display export and its qualifying data.
            races = load_races(db)
            history = {}
            for year in sorted({r.year for r in races}):
                for events in race_events(con, {}, year).values():
                    for event in events:
                        history[event['race_id'], event['driver_id']] = {key:event[key] for key in (
                            'race_id','date','constructor_id','started','race_teammate_comparable',
                            'race_teammate','race_teammate_ahead')}
            snapshots, diagnostic = replay(races, history)
    args.out.mkdir(parents=True,exist_ok=True)
    payload=dict(schema_version=2,year=2026,classification='Historical reference only; not an eligible 2027 event roster.',
                 source=source,recent_card_window='last eight driver entries',
                 qualifying_gap='200 * (teammate_ms - own_ms) / (teammate_ms + own_ms), deepest shared segment; positive is faster',
                 retirements='Conservative grouping of F1DB labels, not verified causes. Classified retirees can have numbered results.',
                 driver_cards=driver_cards, practice_only=practice_only)
    with (args.out/'driver-cards.json').open('x',encoding='utf-8') as f:
        json.dump(payload,f,indent=2,allow_nan=False)
    if args.cards_only:
        return
    for name,data in [('as-of-race.json',dict(source=source,snapshots=snapshots)),
                      ('race-experiment.json',dict(source=source,**diagnostic))]:
        with (args.out/name).open('x',encoding='utf-8') as f: json.dump(data,f,indent=2,allow_nan=False)
    flat=[dict((k,v) for k,v in row.items() if not isinstance(v,(list,dict))) |
          dict(constructors=' / '.join(x['constructor_id'] for x in row['assignments']),
               mechanical=row['disposition'].get('mechanical_label',0),
               incident=row['disposition'].get('incident_label',0),
               other_or_unknown=row['disposition'].get('other_or_unknown_retirement',0)) for row in driver_cards]
    with (args.out/'2026-driver-form-cards.csv').open('x',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(flat[0])); writer.writeheader(); writer.writerows(flat)
    coverage = defaultdict(Counter)
    for snap in snapshots:
        for d in snap['drivers']:
            stats = coverage[d['driver_id'], d['constructor_id']]
            stats['entries'] += 1
            stats[d['coverage']] += 1
            stats['nonzero'] += int(d['offset'] != 0)
    with (args.out/'signal-coverage.csv').open('x',encoding='utf-8-sig',newline='') as f:
        fields = ('entries','paired','nonzero','debut','team_reset','no_clean_pair')
        writer = csv.writer(f)
        writer.writerow(['driver_id','constructor_id',*fields])
        for (driver, team), stats in sorted(coverage.items()):
            writer.writerow([driver, team, *(stats[field] for field in fields)])
    print(json.dumps(dict(drivers=len(driver_cards),race_starts=sum(x['starts'] for x in driver_cards),
          uncertain_starts=sum(x['uncertain_starts'] for x in driver_cards),practice_only=len({x['driver_id'] for x in practice_only}),
          timed_driver_pairs=sum(x['qualifying_timed_pairs'] for x in driver_cards),race_count=diagnostic['race_count'],
          summary=diagnostic['summary']),indent=2))


if __name__=='__main__':
    main()
