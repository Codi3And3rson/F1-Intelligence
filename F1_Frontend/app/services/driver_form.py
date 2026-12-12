"""Read-only adapter for the standalone driver-cards.json export."""
from math import isfinite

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
    cards = data['driver_cards']
    require(isinstance(cards, list) and cards and isinstance(data['practice_only'], list))
    ids = set()
    for card in cards:
        identity(card)
        require(card['driver_id'] not in ids)
        ids.add(card['driver_id'])
        validate_card(card)
    practice = {}
    for row in data['practice_only']:
        identity(row)
        constructor(row)
        require(row['driver_id'] not in ids)
        require(type(row['practice_weekends']) is int and row['practice_weekends'] > 0)
        practice.setdefault(row['driver_id'], []).append(row)
    return cards, practice
