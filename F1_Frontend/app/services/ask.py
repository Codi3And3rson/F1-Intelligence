"""Single-turn worker. Only the question and bounded explanation choices go to Qwen."""
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import re
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.ask_evidence import Unavailable, opener, readiness, saved
from app.services.ask_form import quick


ROUTE = """Translate the question to one JSON object only. For a first race winner
query or season opener use resolve_event. Example: Who wins the first race of the 2031 season? -> {"action":"resolve_event","year":2031}. Extract the requested year.
For 'Use what we have' or 'Use what we have now' use {"action":"quick_estimate"}.
For anything else use {"action":"unsupported"}. No extra fields, tools or predictions."""
OPT_IN = re.compile(r'use what we have(?: now)?[.!]?', re.I)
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


def route(question, prior, ask):
    obj = decode(ask(ROUTE, question))
    if OPT_IN.fullmatch(question):
        if obj != {'action': 'quick_estimate'}:
            raise Unavailable(REJECT)
        if not prior:
            raise Unavailable('Ask about a season opener first.')
        return prior['year'], True
    years = re.findall(r'\b\d{4}\b', question)
    if len(years) != 1 or not re.search(r'\b(first race|season opener|opening race|round (one|1))\b', question, re.I):
        raise Unavailable('Please specify one season and its opening race.')
    year = int(years[0])
    if type(obj.get('year')) is not int or obj != {'action': 'resolve_event', 'year': year}:
        raise Unavailable(REJECT)
    return year, False


def leaders(rows):
    first, second = sorted(rows, key=lambda r: r['win_probability'], reverse=True)[:2]

    def label(row):
        name = row.get('name') or row['driver'].replace('-', ' ').title()
        return f"{name} ({row['win_probability']:.2%})"

    return f'Top pick {label(first)}. Closest contender {label(second)}.'


def explain(ask, context, choices):
    # Only app-authored, result-specific sentences can reach the transcript.
    prompt = 'Choose the most useful explanation. Return only {"choice":"a"} or {"choice":"b"}.'
    try:
        obj = decode(ask(prompt, context + '\n' + json.dumps(choices)))
        if obj in ({'choice': 'a'}, {'choice': 'b'}):
            return choices[obj['choice']]
    except Unavailable:
        pass
    return 'Model explanation unavailable or rejected.'


def answer(question, prior, root, folder, ask=chat):
    year, opted = route(question.strip(), prior, ask)
    event = opener(root, year)
    event['id'], missing = readiness(folder / 'Dot-Source-Intake', event)
    title = f"{event['name']} · {event['date']}"
    if opted:
        if prior != event:
            raise Unavailable('The event changed. Ask about the opener again.')
        result = quick(root, folder, event)
        lines = [f'Quick Estimate · {title}']
        if 'rows' in result:
            lines += [leaders(result['rows']),
                      f"Assumption: all {len(result['rows'])} announced season drivers race. No event entries were used."]
        else:
            lines += ['No complete matched lineup. Recent-form ranking only, without race odds.',
                      ' · '.join(f'{i}. {name}' for i, name in enumerate(result['ranking'][:5], 1))]
        if missing:
            lines.append('Unverified: ' + ' and '.join(missing) + '.')
        lines += [f"F1DB {result['revision']} · {result['races']} races through {result['through']} (CC BY 4.0).",
                  'Excluded grid, qualifying, practice, weather and tyres. Outside benchmark scoring.',
                  explain(ask, 'Recent form only. ' + lines[1], dict(
                      a='Recent finishes carry more weight than older results.',
                      b='Driver form excludes separate team and circuit adjustments.'))]
        return dict(text='\n'.join(lines), estimate=result)
    report = saved(folder / 'log', event)
    if report:
        inputs = ', '.join(f"{key} {report['inputs'][key]['revision']}" for key in ('schedule', 'roster', 'history'))
        return dict(text='\n'.join([f'Saved pre-weekend forecast · {title}', leaders(report['methods']['engine']),
                                    f"Engine inputs: {inputs}. Trained through {report['training_through']}.",
                                    explain(ask, 'Saved pre-weekend engine forecast.',
                                            dict(a='Starting positions were excluded.', b='Win chances depend on the logged field.'))]))
    lines = [title, 'No eligible saved forecast.']
    if missing:
        lines.append('Missing verified inputs: ' + ' and '.join(missing) + '.')
    lines.append('Choose “Use what we have” for a separate recent-form Quick Estimate.')
    return dict(text='\n'.join(lines), pending=event)


if __name__ == '__main__':
    request = json.load(sys.stdin)
    sys.path.insert(0, request['engine'])
    try:
        if not os.getenv('F1_ASK_EVIDENCE'):
            raise Unavailable('Set the local evidence folder in F1_ASK_EVIDENCE.')
        reply = answer(request['question'], request['prior'], Path(request['root']), Path(os.environ['F1_ASK_EVIDENCE']))
    except Unavailable as exc:
        reply = dict(error=str(exc))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        reply = dict(error='Local evidence is missing or invalid. Check the data and evidence folders.')
    print(json.dumps(reply, allow_nan=False))
