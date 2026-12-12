"""Read-only adapter for the standalone driver-cards.json export."""
from math import isfinite
from urllib.parse import urlsplit

from app.core.state import read_json

VERSION = 'v2026.23.0'


def require(condition):
    if not condition:
        raise ValueError('Invalid driver form data')


def identity(row):
    for key in ('driver_id', 'name'):
        require(isinstance(row[key], str) and row[key].strip())


def constructor(row):
    require(isinstance(row['constructor_id'], str) and row['constructor_id'].strip())


def validate_card(card):
    events = card['events']
    require(isinstance(events, list) and events)
    rounds = set()
    for event in events:
        constructor(event)
        require(event['driver_id'] == card['driver_id'])
        number = event['round']
        require(type(number) is int and number > 0 and number not in rounds)
        rounds.add(number)
        require(type(event['started']) in (bool, type(None)))
        require(isinstance(event['status'], str) and event['status'])
        require(isinstance(event['disposition'], str))
        for key in ('retirement_reason', 'qualifying_teammate', 'grid_status'):
            require(event[key] is None or isinstance(event[key], str))
        for key in ('numbered_grid', 'classified_position'):
            require(event[key] is None or (type(event[key]) is int and event[key] > 0))
        gain = event['positions_gained']
        if gain is not None:
            require(type(gain) is int and event['grid_status'] == 'numbered'
                    and event['numbered_grid'] and event['classified_position']
                    and event['started'] and not event['retirement_reason'])
        require(event['qualifying_ahead'] is None or type(event['qualifying_ahead']) is bool)
    events.sort(key=lambda e: e['round'])
    for key in ('starts', 'qualifying_decisions', 'qualifying_timed_pairs', 'numbered_gain_samples'):
        require(type(card[key]) is int and 0 <= card[key] <= len(events))
    require(card['starts'] == sum(e['started'] is True for e in events))
    ahead = card['qualifying_ahead']
    require(type(ahead) is int and 0 <= ahead <= card['qualifying_decisions'])
    for key, samples in [('median_positions_gained', 'numbered_gain_samples'),
                         ('qualifying_median_faster_pct', 'qualifying_timed_pairs')]:
        value = card[key]
        require(value is None if not card[samples] else type(value) in (int, float) and isfinite(value))


def load_form(path):
    data = read_json(path)
    if data['year'] != 2026 or data['source']['version'] != VERSION:
        raise ValueError('Wrong season or source')
    version = data.get('schema_version',1)
    require(version in (1,2))
    if version == 2:
        require(data['source']['sha256']=='07ab1ff7725546e0dccb656f374ba4503ec27d66ed4d257d377866a240d993bc')
    cards = data['driver_cards']
    require(isinstance(cards, list) and cards and isinstance(data['practice_only'], list))
    ids = set()
    for card in cards:
        identity(card)
        require(card['driver_id'] not in ids)
        ids.add(card['driver_id'])
        validate_card(card)
        if version == 2:
            validate_context(card)
        else:
            require('windows' not in card)
    for card in cards:
        rows = card.get('announced_substitutions')
        if rows is not None:
            require(isinstance(rows,list))
            for row in rows:
                validate_notice(row, ids)
    practice = {}
    for row in data['practice_only']:
        identity(row)
        constructor(row)
        require(row['driver_id'] not in ids)
        require(type(row['practice_weekends']) is int and row['practice_weekends'] > 0)
        if version == 2:
            require(isinstance(row['events'],list) and all(type(e['round']) is int for e in row['events']))
        practice.setdefault(row['driver_id'], []).append(row)
    return cards, practice


def validate_context(card):
    events = card['events']
    ids = {e['race_id'] for e in events}
    require(len(ids)==len(events) and all(type(i) is int for i in ids))

    def sample(item):
        value, n, races = item['value'], item['n'], item['race_ids']
        require(type(n) is int and isinstance(races, list) and n == len(races) == len(set(races)))
        require(set(races) <= ids)
        require(value is None or type(value) in (float,int) and isfinite(value))

    for key in ('last_5','last_10','season'):
        w = card['windows'][key]
        for name in ('starts','classified','median_finish','points_per_start','retirements','non_starts',
                     'mechanical_label','incident_label','other_or_unknown_retirement','unresolved_status'):
            sample(w[name])
        require(w['starts']['n'] == min(card['starts'], {'last_5':5,'last_10':10,'season':len(events)}[key]))
    sample(card['samples']['latest_team'])
    for key in ('assignments','lineups','comparisons','practice_only_events'):
        require(isinstance(card[key],list))
        for row in card[key]:
            constructor(row)
    require(card['assignments'] and card['lineups'])
    for row in card['assignments'] + card['lineups']:
        require(type(row['first_round']) is int and type(row['last_round']) is int)
    for row in card['assignments']:
        require(type(row['starts']) is int)
    for row in card['lineups']:
        require(isinstance(row['drivers'],list) and all(isinstance(d,str) for d in row['drivers']))
    for row in card['practice_only_events']:
        require(type(row['round']) is int)
    for row in card['comparisons']:
        require(isinstance(row['teammate_id'],str))
        for key in ('qualifying','gap','race'):
            sample(row[key])


def validate_notice(row, ids):
    def link(url):
        require(isinstance(url,str))
        parsed = urlsplit(url)
        require(parsed.scheme == 'https' and parsed.netloc in
                ('www.formula1.com','haasf1team.com','www.haasf1team.com'))
    constructor(row)
    require(row['incoming_driver_id'] in ids and
            (row['outgoing_driver_id'] is None or row['outgoing_driver_id'] in ids))
    require(type(row['verified']) is bool and type(row['race_id']) is int and type(row['round']) is int)
    for key in ('id','event','scope','role'):
        require(isinstance(row[key],str) and row[key])
    for key in ('published','supersedes','revision_published','note'):
        require(row.get(key) is None or isinstance(row[key],str))
    require('published' in row)
    if row['source_url'] is not None:
        link(row['source_url'])
    else:
        require(not row['verified'])
    actual = row['actual']
    if row['scope']=='FP1':
        require(actual['session']=='FP1' and actual['appeared'] in (True,None))
    else:
        require(actual['session']=='Race' and type(actual['started']) in (bool,type(None)))
        require(actual['status'] is None or isinstance(actual['status'],str))
    if row.get('recap'):
        link(row['recap']['source_url'])
        require(all(isinstance(row['recap'][k],str) for k in ('published','fact')))
