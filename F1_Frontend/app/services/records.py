"""Read-only Ask F1 lookups. No model text enters a record or a verdict."""
from contextlib import closing
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import sqlite3
from unicodedata import normalize

from app.services.comparison import compare
from app.services.driver_form import load_form
from app.services.engine import parse_report

ARCHIVE = '07ab1ff7725546e0dccb656f374ba4503ec27d66ed4d257d377866a240d993bc'
DATABASE = '45f41354d72c24060daf6160c18c924e21a5cb074977778b26de25c53069b836'
SESSIONS = {'Race': 'RACE_RESULT', 'Qualifying': 'QUALIFYING_RESULT',
            'FP1': 'FREE_PRACTICE_1_RESULT', 'Grid': 'STARTING_GRID_POSITION'}
DEMO = 'Did Lando Norris win Silverstone from pole in 2025?'
FOLLOW = 'How close was our prediction?'
UNKNOWN = 'Not enough evidence'


def words(text):
    plain = normalize('NFKD', text.casefold()).encode('ascii', 'ignore').decode()
    return ' '.join(re.findall('[a-z0-9]+', plain))


def contains(text, term):
    return ' ' + words(term) + ' ' in ' ' + text + ' '


def name(driver):
    return driver.replace('-', ' ').title()


def position(value):
    return 'Pit lane' if value == 'PL' else 'P'+value if value and value.isdigit() else value or '—'


def verdict(parts):
    if not parts or any(v is None for v in parts):
        return UNKNOWN
    return 'Verified' if all(parts) else 'Partly true' if any(parts) else 'Contradicted'


def database(settings):
    cache = Path(os.getenv('F1_ENGINE_CACHE', Path(settings['engine_root'])/'cache'))
    path = (cache/(ARCHIVE+'.sqlite')).resolve()
    with path.open('rb') as f:
        if file_digest(f, 'sha256').hexdigest() != DATABASE:
            raise ValueError('Unverified database')
    con = sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1', uri=True)
    con.row_factory = sqlite3.Row
    return con


def result(kind, text, **extra):
    return dict(kind=kind, text=text, **extra)


def preview_demo():
    # Three selected position values from the pinned F1DB release, race 1137.
    # This is only reachable from the explicit demo button, never from forecast inputs.
    event = dict(id=1137, year=2025, date='2025-07-06', name='Silverstone')
    source = ('F1DB v2026.23.0, race 1137. Selected values, reformatted.\n'
              'https://github.com/f1db/f1db/releases/tag/v2026.23.0\n'
              'https://creativecommons.org/licenses/by/4.0/')
    return dict(season=2025, event=event, session='Race'), result(
        'Sample demo',
        'Lando Norris won after starting from P3. Max Verstappen started on pole. '
        'This bundled sample demonstrates a claim check. Set up F1DB for full history.',
        verdict=verdict([True, False]),
        table=[['Driver', 'Grid', 'Race'], ['Lando Norris', 'P3', 'P1']],
        sources={'Sample data': source})


def replay(settings, event, rows):
    matches = []
    root = Path(settings['project_location'])
    for path in root.glob('*/*forecast.json'):
        try:
            raw = path.read_bytes()
            report = json.loads(raw)
            request = report['request']
            if request['date'] != event['date'] or request['stage'] != 'roster':
                continue
            if (report['stage'] != 'roster' or report['source']['database_sha256'] != DATABASE
                    or report['source']['sha256'] != ARCHIVE
                    or report['training_through'] >= event['date']
                    or any(e.get('grid') is not None for e in request['entries'])):
                raise ValueError
            parse_report(report, 'forecast')
            history = dict(races=[(event['id'], event['year'], event['round'], event['date'])],
                           source=report['source'], results=[
                               (event['id'], r['driver_id'], r['constructor_id'],
                                r['position_display_order'], r['position_text'])
                               for r in rows if r['type'] == 'RACE_RESULT'])
            _, _, compared = compare(report, history)
            winner, = [r for r in compared if r[5] == 1 and r[4] == '1']
            prediction, = [r for r in report['results'] if r['driver'] == winner[0]]
            if prediction['win'] != prediction['position_probabilities'][0]:
                raise ValueError
            matches.append((report, prediction, path, sha256(raw).hexdigest()))
        except (ValueError, KeyError, OSError, TypeError, IndexError, AttributeError):
            continue
    if len(matches) != 1:
        raise ValueError('Missing or ambiguous replay')
    return matches[0]


def seat(cards, event, driver, rows, sources, practice):
    notices = {r['id']: r for card in cards for r in card.get('announced_substitutions', [])
               if r['verified'] and r['race_id'] == event['id'] and r['incoming_driver_id'] == driver
               and r['scope'] == 'FP1'}
    if len(notices) != 1:
        return None
    notice = next(iter(notices.values()))
    recap = notice.get('recap')
    team = notice['constructor_id']
    starters = [r['driver_id'] for r in rows if r['type'] == 'RACE_RESULT'
                and r['constructor_id'] == team and (r['race_laps'] or 0) > 0]
    sources['Seat Change Timeline'] = notice['id']+'\n'+notice['source_url']
    if recap:
        sources['Team recap'] = recap['fact']+'\n'+recap['source_url']
    appeared = notice['actual']['appeared']
    if recap and appeared is False:
        return result('Claim Check', 'The team recap and practice record disagree.', verdict=UNKNOWN)
    fact = recap['fact'] if recap else 'The notice covers FP1 only.'
    if appeared is None and recap:
        fact += ' F1DB does not confirm an FP1 time.'
    if starters:
        fact += ' Race starters for '+name(team)+': '+' and '.join(map(name, starters))+'.'
    claim = (appeared is True or bool(recap)) if practice else driver in starters
    known = (appeared is not None or recap) if practice else len(starters) == 2
    return result('Claim Check', fact, verdict=verdict([claim if known else None]))


def describe(settings, event, rows, text, session):
    sources = {}
    records = {}
    conflicts = set()
    for r in rows:
        key = r['type'], r['driver_id']
        if key in records and records[key] != r['position_text']:
            conflicts.add(key)
        records[key] = r['position_text']
    def evidence(label, driver=None):
        kind = SESSIONS[label]
        items = [r for r in rows if r['type'] == kind and (not driver or r['driver_id'] == driver)]
        if items:
            sources[label] = (f"F1DB v2026.23.0 · CC BY 4.0\nrace_data · race {event['id']}\n{kind}\n\n" +
                              '\n'.join(f"{r['driver_id']}  ·  {position(r['position_text'])}" for r in items))

    if re.search(r'\b(prediction|forecast|replay|estimate|odds|predict)\b', text):
        try:
            report, winner, path, digest = replay(settings, event, rows)
        except ValueError:
            return result('Retrospective replay', 'No unique, verified saved roster-only replay is available for this race.')
        top = max(report['results'], key=lambda r: r['win'])
        evidence('Race', winner['driver'])
        sources['Saved replay'] = f"{path}\n\n{winner['driver']} · win {winner['win']}\nSHA-256\n{digest}"
        return result('Retrospective replay',
                      f"{name(winner['driver'])} won. The roster-only replay gave the winner a {winner['win']:.2%} chance. "
                      f"Top pick: {name(top['driver'])} ({top['win']:.2%}).\n"
                      f"History through {report['training_through']}. No starting grid was used.",
                      sources=sources, compare=digest)
    drivers = {r['driver_id'] for r in rows}
    matches = [d for d in drivers if contains(text, d) or contains(text, d.split('-')[-1])]
    cards = []
    if event['year'] == 2026 and settings.get('driver_form_path'):
        try:
            cards, _ = load_form(Path(settings['driver_form_path']))
        except (OSError, ValueError, KeyError, TypeError):
            pass
        for card in cards:
            d = card['driver_id']
            if d not in matches and (contains(text, d) or contains(text, d.split('-')[-1])):
                matches.append(d)
    driver = matches[0] if len(matches) == 1 else None
    claim = bool(re.search(r'\b(did|was|won|claim|true|from pole|started|finished|drove)\b', text))
    if text.startswith(('who ', 'what ', 'where ', 'how ')) and 'true' not in text:
        claim = False
    if claim and not driver and re.search(r'\b(he|she|they|this driver)\b', text):
        return result('Ask F1', 'Which driver?', missing='driver')
    if claim and not driver:
        return result('Claim Check', 'I need one identifiable driver in this event.', verdict=UNKNOWN)
    if driver and cards and re.search(
            r'\b(practice|fp1|race|start|started|drive|drove|raced)\b', text) and 'win' not in text:
        answer = seat(cards, event, driver, rows, sources, session == 'FP1')
        if answer:
            evidence('Race')
            return dict(answer, sources=sources)
    show = [session] if session != 'Race' else ['Grid', 'Race']
    for label in show:
        evidence(label, driver if claim else None)
    if any((SESSIONS[k], d) in conflicts for k in show for d in (matches or drivers)):
        return result('Claim Check', 'The recorded positions disagree. See both entries.', verdict=UNKNOWN, sources=sources)
    def slot(label, d):
        return records.get((SESSIONS[label], d))
    ordered = [r['driver_id'] for r in rows if r['type'] == SESSIONS[session]]
    if driver:
        ordered = [driver]
    table = [['Driver']+show]+[[name(d)]+[position(slot(k, d)) for k in show] for d in ordered[:5]]
    if claim:
        checks = []
        if re.search(r'\b(win|won|winner)\b', text):
            checks.append((session, '1'))
        if 'pole' in text:
            checks.append(('Grid', '1'))
        for verb, pos in re.findall(r'\b(start|started|finish|finished|qualified|qualify) (?:in )?p?(\d+)', text):
            checks.append(('Grid' if verb.startswith('start') else 'Qualifying' if verb.startswith('qual') else 'Race', pos))
        start = re.search(r'\bfrom (?:p|position )(\d+)\b', text)
        if start:
            checks.append(('Grid', start[1]))
        if 'pit lane' in text:
            checks.append(('Grid', 'PL'))
        parts = []
        for label, expected in checks:
            evidence(label, driver)
            actual = slot(label, driver)
            parts.append(actual == expected if actual and (actual.isdigit() or actual == 'PL') else None)
        if (re.search(r'\b(not|never|or|didn t|without|fastest lap|sprint)\b', text)
                or (' and ' in text and len(checks) < 2)):
            parts = []
        grid, finish = slot('Grid', driver), slot('Race', driver)
        if session == 'Race' and grid and finish:
            wording = 'won' if finish == '1' else 'finished '+position(finish)
            answer = f'{name(driver)} {wording} after starting from {position(grid)}.'
        else:
            answer = name(driver)+' · '+', '.join(k+' '+position(slot(k, driver)) for k in show)
        if 'pole' in text and grid and grid != '1' and session == 'Race':
            pole = [d for d in drivers if slot('Grid', d) == '1']
            if len(pole) == 1:
                answer += ' '+name(pole[0])+' started on pole.'
                sources['Grid'] += '\n'+pole[0]+'  ·  P1'
        if not parts or None in parts:
            answer += ' I can’t verify the full claim from these records.'
        return result('Claim Check', answer, verdict=verdict(parts), table=table, sources=sources)
    if not ordered or not slot(session, ordered[0]):
        return result('Historical Result', 'No matching session record is available.', sources=sources)
    first = ordered[0]
    value = position(slot(session, first))
    summary = f'{name(first)} · {session} · {value}'
    if session == 'Race' and value == 'P1':
        summary = f"{name(first)} won at {event['name']} in {event['year']}."
    return result('Historical Result', summary,
                  table=table, sources=sources)


def lookup(settings, text, context, compare_digest=None):
    """Return (context, answer). None hands prospective requests to the existing worker."""
    query = words(text)
    years = set(map(int, re.findall(r'\b\d{4}\b', query)))
    previous = context.get('event')
    if len(years) > 1:
        return {}, result('Ask F1', 'Which season?')
    year = next(iter(years), context.get('season'))
    if not year:
        return dict(pending=text), result('Ask F1', 'Which season?')
    if year > 2026:
        follow = re.fullmatch(r'(?:(?:what|how) about )?(qualifying|fp1|practice|grid)', query)
        if follow and previous and previous['year'] == year:
            session = 'FP1' if follow[1] in ('fp1', 'practice') else follow[1].title()
            return dict(season=year, event=previous, session=session), result(
                'Historical Result', f"No verified {session} result for {previous['name']} in the pinned release.")
        return None
    state = dict(season=year)
    try:
        with closing(database(settings)) as con:
            races = con.execute('SELECT id,year,round,date,circuit_id,grand_prix_id FROM race WHERE year=?', (year,))
            events = [dict(r, name=name(r['circuit_id'])) for r in races]
            named = [r for r in events if contains(query, r['circuit_id']) or contains(query, r['grand_prix_id'])
                     or contains(query, 'round '+str(r['round']))
                     or (r['grand_prix_id'] == 'great-britain' and contains(query, 'british'))]
            if not named and re.search(r'\b(\d{1,2})$', query) and context.get('pending_detail'):
                named = [r for r in events if r['round'] == int(query.split()[-1])]
            if not named and query.isdigit() and len(query) < 3:
                named = [r for r in events if r['round'] == int(query)]
            if not named and previous and previous['year'] == year and not re.search(
                    r'\b(switch|change|round|instead|gp|grand prix|at|in (?!fp1|qualifying|practice|the race|p\d|\d{4}))\b', query):
                named = [r for r in events if r['id'] == previous.get('id')]
            if len(named) != 1:
                if compare_digest:
                    raise ValueError('Unknown event')
                return dict(state, pending='' if named else text), result('Ask F1', f'Which race in {year}?')
            event = named[0]
            if 'qualif' in query:
                session = 'Qualifying'
            elif 'fp1' in query or 'practice' in query:
                session = 'FP1'
            elif ('grid' in query or 'who started on pole' in query) and 'did' not in query:
                session = 'Grid'
            else:
                session = 'Race'
            state.update(event=event, session=session)
            rows = con.execute("""SELECT driver_id,constructor_id,type,position_display_order,position_text,race_laps
                FROM race_data WHERE race_id=? AND type IN (?,?,?,?) ORDER BY position_display_order""",
                               (event['id'], *SESSIONS.values())).fetchall()
            if compare_digest:
                report, _, _, digest = replay(settings, event, rows)
                if digest != compare_digest:
                    raise ValueError
                return report
            answer = describe(settings, event, rows, query, session)
            if answer.pop('missing', None):
                state['pending'] = text
            return state, answer
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        if compare_digest:
            raise ValueError('Replay unavailable or changed.')
        return state, result('Claim Check', 'The pinned local records could not be verified.', verdict=UNKNOWN)
