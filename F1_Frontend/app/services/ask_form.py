"""Exploratory recent form. No event request, prediction job or log writer."""
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timezone
import json
import re
import sqlite3
from tempfile import TemporaryDirectory

from app.services.ask_evidence import Unavailable, instant, read, verified


def announced(folder, year, names):
    """Require a single complete announcement and unique historical driver matches."""
    notes = list(folder.glob('*PUBLIC_SOURCE_RESEARCH*.md'))
    if len(notes) != 1:
        return []
    text = notes[0].read_text(encoding='utf-8-sig')
    block = re.search(rf'{year} grid is complete and names (\d+) season seats:\s*\n((?:- .+\n)+)', text)
    if not block or f'{year} F1 line-ups confirmed in full' not in text:
        return []
    lookup = defaultdict(list)
    for driver, name in names.items():
        lookup[name.removesuffix(' Jr.')].append(driver)
    teams, drivers, seats = set(), set(), []
    for line in block[2].splitlines():
        team, _, pair = line[2:].partition(': ')
        if not team or team in teams or len(pair.split(', ')) != 2:
            return []
        teams.add(team)
        for name in pair.split(', '):
            ids = lookup[name]
            if len(ids) != 1 or ids[0] in drivers:
                return []
            drivers.add(ids[0])
            seats.append((ids[0], team))
    return seats if len(seats) == int(block[1]) >= 3 else []


def history(root, intake, event):
    from f1engine.data import read_source, load_races

    desc = read(intake / 'history-descriptor.json')
    review = desc['availability']
    proof = json.loads(verified(intake / 'history-availability.json', review['evidence_sha256']))
    now = datetime.now(timezone.utc)
    published = instant(desc['published_at_utc'])
    if (review['status'] != 'verified' or not review['reviewed_by']
            or not published <= instant(review['reviewed_at_utc']) <= now
            or published.date() >= date.fromisoformat(event['date'])
            or proof['subject_sha256'] != desc['sha256']
            or any(desc[k] != proof[k] for k in ('database_sha256', 'revision', 'published_at_utc', 'source_url'))):
        raise Unavailable('History availability could not be verified.')
    with TemporaryDirectory() as cache:
        db, source = read_source(root, cache, desc['revision'])
        if any(source[k] != desc[k] for k in ('sha256', 'database_sha256', 'published_at_utc')):
            raise Unavailable('History differs from the reviewed release.')
        with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as con:
            names = dict(con.execute('SELECT id, name FROM driver'))
        races = load_races(db)
    prior = [r for r in races if r.date <= published.date().isoformat() and r.date < event['date']]
    return prior, names, desc['revision']


def quick(root, folder, event):
    from f1engine.data import Entry
    from f1engine.model import RatingModel
    from f1engine.cli import baseline

    races, names, revision = history(root, folder / 'Dot-Source-Intake', event)
    model = RatingModel()
    for race in races:
        if race.id != event['id'] and race.usable() and (not model.last_date or race.date > model.last_date):
            model.update(race)
    if not model.races:
        raise Unavailable('No usable prior results.')
    model.advance(event['year'])
    seats = announced(folder, event['year'], {d: names[d] for d in model.recent})
    result = dict(kind='quick_estimate', event=event, revision=revision, through=model.last_date,
                  races=model.races, benchmark_eligible=False)
    if not seats:
        ranking = sorted(model.recent, key=model.recent.get, reverse=True)
        return dict(result, ranking=[names[d] for d in ranking])
    entries = [Entry(driver, team) for driver, team in seats]
    seed, samples = 42 + (event['id'] or 0), 8192
    positions = baseline(entries, model, 'recent', seed, samples, False)
    rows = [dict(driver=e.driver, name=names[e.driver], team=e.team, win_probability=float(row[0]),
                 podium_probability=float(row[:3].sum()))
            for e, row in zip(entries, positions, strict=True)]
    return dict(result, assumption='announced season lineup', seed=seed, samples=samples, rows=rows)
