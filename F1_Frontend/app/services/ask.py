"""Single-turn worker. Only the question and bounded explanation choices go to Qwen."""
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import math
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.ask_evidence import Unavailable, readiness, saved
from app.services.ask_context import OPT_IN, SEASON_PROMPT, clarify, intent, plan, resolve
from app.services.ask_form import quick


ROUTE = """Translate to one JSON object only. Any race question, named event, round number,
race switch or season opener (including winner and podium questions) is resolve_event.
Example: What about round two? Season 2031 -> {"action":"resolve_event","year":2031}
Use the supplied season as an integer. For 'Use what we have' or 'Use what we have now'
use {"action":"quick_estimate"}. Otherwise use {"action":"unsupported"}. No extra fields."""
REJECT = 'Unsupported or invalid model reply. No action taken.'


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('Duplicate field')
    return dict(pairs)


def chat(system, question):
    try:
        port = int(os.environ['F1_ASK_PORT'])
        if not 1 <= port <= 65535:
            raise ValueError
        client = HTTPConnection('127.0.0.1', port, timeout=45)
        try:
            body = dict(messages=[dict(role='system', content=system), dict(role='user', content=question)],
                        response_format={'type': 'json_object'}, temperature=0, max_tokens=64)
            client.request('POST', '/v1/chat/completions', json.dumps(body), {'Content-Type': 'application/json'})
            response = client.getresponse()
            if response.status != 200:
                raise OSError
            choice, = json.loads(response.read(16384), object_pairs_hook=unique)['choices']
            message = choice['message']
            if (choice['finish_reason'] != 'stop' or not isinstance(message, dict)
                    or message.get('tool_calls') or message.get('function_call')):
                raise ValueError
            return message['content']
        finally:
            client.close()
    except (OSError, HTTPException, KeyError, TypeError, ValueError) as exc:
        raise Unavailable('Local model unavailable or invalid response. Check the local server and port.') from exc


def decode(raw):
    try:
        obj = json.loads(raw, object_pairs_hook=unique)
        if isinstance(obj, dict):
            return obj
    except (ValueError, TypeError, RecursionError):
        pass
    raise Unavailable(REJECT)


def authorize(question, season, opted, ask):
    if ask is None:  # Local buttons still require deterministic event and consent checks.
        return
    expected = dict(action='quick_estimate') if opted else dict(action='resolve_event', year=season)
    prompt = question if opted else f'{question}\nSeason {season}'
    obj = decode(ask(ROUTE, prompt))
    if obj != expected or (not opted and type(obj.get('year')) is not int):
        raise Unavailable(REJECT)


def leaders(rows, metric):
    def name(row):
        return row.get('name') or row['driver'].replace('-', ' ').title()

    if metric == 'podium':
        if not any('podium_probability' in r for r in rows):
            return 'This report only has winner odds. Podium probabilities are unavailable.'
        values = [r.get('podium_probability') for r in rows]
        if (not all(type(p) in (float, int) and r['win_probability'] <= p <= 1
                    for r, p in zip(rows, values)) or not math.isclose(sum(values), 3, abs_tol=1e-8)):
            return 'This report has incomplete or invalid podium probabilities.'
        best = sorted(rows, key=lambda r: r['podium_probability'], reverse=True)[:3]
        chances = [f"{name(r)} ({r['podium_probability']:.2%})" for r in best]
        return 'Highest podium chances (finish 1st–3rd): ' + ', '.join(chances) + '.'

    first, second = sorted(rows, key=lambda r: r['win_probability'], reverse=True)[:2]

    def label(row):
        return f"{name(row)} ({row['win_probability']:.2%})"

    return f'Top pick {label(first)}. Closest contender {label(second)}.'


def explain(ask, context, choices):
    # Only app-authored, result-specific sentences can reach the transcript.
    if ask is None:
        return choices['a']
    prompt = 'Choose the most useful explanation. Return only {"choice":"a"} or {"choice":"b"}.'
    try:
        obj = decode(ask(prompt, context + '\n' + json.dumps(choices)))
        if obj in ({'choice': 'a'}, {'choice': 'b'}):
            return choices[obj['choice']]
    except Unavailable:
        pass
    return 'Model explanation unavailable or rejected.'


def answer(question, prior, root, folder, ask=chat):
    question = question.strip()
    prior = prior or {}
    state, follow = intent(question, prior)
    leg = plan(question, prior)
    season = state['season']
    if leg == 'opener':
        if not season:
            return dict(text=SEASON_PROMPT, state=dict(await_year=True))
        state.update(metric='winner', pending=True)
        question = 'Who wins the season opener?'
    elif leg == 'second':
        state['metric'] = 'podium'
        question = 'Who is most likely to podium in round two?'
    metric = state['metric']
    opted = bool(OPT_IN.fullmatch(question))
    previous = prior.get('event')
    if opted or follow:
        if not previous:
            raise Unavailable(clarify(season))
        if opted:
            if not prior.get('offer'):
                raise Unavailable('No estimate is pending for this race.')
            authorize(question, season, True, ask)
        if prior.get('pending'):
            state['pending'] = True
        event = resolve(root, season, f"Round {previous['round']}")
    else:
        previous_round = previous['round'] if previous and previous['year'] == season else prior.get('previous_round')
        try:
            event = resolve(root, season, question, previous_round)
        except Unavailable:
            if leg != 'second':
                raise
            return dict(state=state, text=f'Cannot identify round two for {season}. '
                        'The local calendar is missing, ambiguous or unverifiable. No podium odds shown.')
        authorize(question, season, False, ask)
    event['id'], missing = readiness(folder / 'Dot-Source-Intake', event)
    if (opted or follow) and event != previous:
        raise Unavailable('The event changed. ' + clarify(season))
    state['event'] = event
    missing_text = ', '.join(missing)
    title = f"{event['name']} · Round {event['round']} · {event['date']}"
    cached = prior.get('estimate') if follow else None
    def completed(lines, store=False):
        if state.get('pending'):
            try:
                name = resolve(root, season, 'Round 2')['name']
            except Unavailable:
                name = 'round two'
            state['next'] = f'Next: {name} podium'
            lines.append(state['next'])
        return dict(text='\n'.join(lines), state=state, store=store)

    if opted or cached:
        result = quick(root, folder, event) if opted else cached
        if result['event'] != event:
            raise Unavailable(clarify(season))
        state['estimate'] = result
        lines = [f'Quick Estimate · {title}']
        if 'rows' in result:
            lines += [leaders(result['rows'], metric),
                      f"Assumption: all {len(result['rows'])} announced season drivers race. No event entries were used."]
        else:
            lines += ['No complete matched lineup. Recent-form ranking only, without race odds.',
                      ' · '.join(f'{i}. {name}' for i, name in enumerate(result['ranking'][:5], 1))]
        if missing:
            lines.append('Unverified: ' + missing_text + '.')
        lines += [f"F1DB {result['revision']} · {result['races']} races through {result['through']} (CC BY 4.0).",
                  'Excluded grid, qualifying, practice, weather and tyres. Outside benchmark scoring.',
                  explain(ask, 'Recent form only. ' + lines[1], dict(
                      a='Recent finishes carry more weight than older results.',
                      b='Driver form excludes separate team and circuit adjustments.'))]
        return completed(lines, opted)
    report = saved(folder / 'log', event)
    if report:
        inputs = ', '.join(f"{key} {report['inputs'][key]['revision']}" for key in ('schedule', 'roster', 'history'))
        lines = [f'Saved pre-weekend forecast · {title}', leaders(report['methods']['engine'], metric),
                 f"Engine inputs: {inputs}. Trained through {report['training_through']}.",
                 explain(ask, 'Saved pre-weekend engine forecast.',
                         dict(a='Starting positions were excluded.', b='Win chances depend on the logged field.'))]
        return completed(lines)
    lines = [title, 'No eligible saved forecast.']
    if missing:
        lines.append('Missing verified inputs: ' + missing_text + '.')
    lines.append('Quick Estimate assumes all announced season drivers race. Recent form only, without grid, qualifying, practice, weather or tyres. If the lineup is incomplete, only a ranking is available.')
    state['offer'] = True
    lines.append(f"Choose “Estimate {event['name']}” for a recent-form {metric} estimate.")
    return dict(text='\n'.join(lines), state=state)


if __name__ == '__main__':
    request = json.load(sys.stdin)
    sys.path.insert(0, request['engine'])
    try:
        if not os.getenv('F1_ASK_EVIDENCE'):
            raise Unavailable('Set the local evidence folder in F1_ASK_EVIDENCE.')
        if 'F1_ASK_SERVER' in os.environ and os.getenv('F1_ASK_PORT'):
            from app.services.local_server import wait_for_model
            if not wait_for_model():
                raise Unavailable('Local model unavailable. Check the model and Vulkan server in local.json.')
        reply = answer(request['question'], request['prior'], Path(request['root']), Path(os.environ['F1_ASK_EVIDENCE']),
                       ask=None if request.get('offline') else chat)
    except Unavailable as exc:
        reply = dict(error=str(exc))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        reply = dict(error='Local evidence is missing or invalid. Check the data and evidence folders.')
    print(json.dumps(reply, allow_nan=False))
