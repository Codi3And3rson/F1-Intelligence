"""Session intent and local calendar matching. Never parse the transcript."""
import re

from app.services.ask_evidence import Unavailable, calendar

OPT_IN = re.compile(r'use what we have(?: now)?[.!]?', re.I)
PODIUM = re.compile(r'\b(?:podiums?|top[- ](?:three|3))\b', re.I)
WIN = re.compile(r'\b(?:wins?|winner|winning|victory)\b', re.I)
# Reuse the previous race only for a standalone metric question.
FILLER = re.compile(
    r"\b(?:and|what|about|how|who|is|are|the|a|on|for|this|that|same|race|there|here|"
    r"makes?|gets?|finishes|finish|will|would|likely|most|to|their|chances?|odds|"
    r"probabilities|probability|please|show|me|give|can|you|predict|instead|then|now|"
    r"drivers?|of|in|results?|picks?|at|it|your|predictions?|estimates?|else|contenders?|"
    r"which|look|like|does|could|be|end|up|us|projected|each|my|s|we|see)\b", re.I)
ROUND = re.compile(r'\b(?:round|race)\s*#?\s*(\d{1,2}|one|two|three)\b', re.I)
ORDINAL = re.compile(r'\b(first|second|third|1st|2nd|3rd|opening|next)\s+(?:race|round|grand prix|gp)\b', re.I)
NUMBERS = dict(one=1, first=1, opening=1, two=2, second=2, three=3, third=3)


PAIR = re.compile(
    r"(?:in (?:the )?\d{4}(?: season)?,? )?who wins (?:the )?(?:\d{4} )?(?:season )?opener"
    r"(?: (?:in|of) (?:the )?\d{4}(?: season)?)?[,?]? (?:and )?then (?:find out )?"
    r"who(?:['’]s| is) most likely to podium in round (?:two|2)(?: in \d{4})?[?.!]?", re.I)
SEASON_PROMPT = "I can check the opener’s winner and round two’s podium chances. Which season?"


def plan(text, prior):
    """Only carry a fixed second leg, never model text, odds or permission."""
    text = ' '.join(text.split())
    if (PAIR.fullmatch(text) and len(set(re.findall(r'\d{4}', text))) <= 1
            or prior.get('await_year') and re.fullmatch(r'\d{4}', text)):
        return 'opener'
    if prior.get('next') and text.casefold() in ('next', prior['next'].casefold()):
        return 'second'
    return None


def intent(text, prior):
    years = {int(y) for y in re.findall(r'\b\d{4}\b', text)}
    season = prior.get('season')
    if years:
        season = years.pop() if len(years) == 1 else None
    podium, win = bool(PODIUM.search(text)), bool(WIN.search(text))
    metric = 'podium' if podium else 'winner' if win else prior.get('metric', 'winner')
    rest = FILLER.sub('', WIN.sub('', PODIUM.sub('', text.replace("'", " ").replace("’", " "))))
    follow = (podium or win) and not rest.strip(' \t?.,!:-')
    return dict(season=season, metric=metric), follow


def clarify(season):
    return f'Which round of the {season} season do you mean?' if season else 'Which season and round do you mean?'


def resolve(root, season, text, previous_round=None):
    if not season:
        raise Unavailable(clarify(season))
    try:
        races = calendar(root, season)
    except (OSError, KeyError, TypeError, ValueError, Unavailable) as exc:
        raise Unavailable('The local calendar could not be verified. ' + clarify(season)) from exc
    text = text.casefold().strip(' .?!')
    # A race being left is never a candidate destination.
    destination = re.search(r'\b(?:switch|change|move|from)\b.*?\bto\s+(.+)', text)
    if destination:
        text = destination[1]
    elif re.search(r'\b(?:switch|change|move) (?:away )?from\b', text):
        raise Unavailable(clarify(season))
    if re.search(r'\b(?:or|except|not|another|different)\b', text):
        raise Unavailable(clarify(season))
    rounds = set()
    for word in ROUND.findall(text) + ORDINAL.findall(text):
        if word == 'next':
            if previous_round is None:
                raise Unavailable(clarify(season))
            rounds.add(previous_round + 1)
        else:
            rounds.add(NUMBERS[word] if word in NUMBERS else int(re.match(r'\d+', word)[0]))
    if re.search(r'\b(?:season )?opener\b', text):
        rounds.add(1)
    if re.fullmatch(r'\d{1,2}|one|two|three', text):
        rounds.add(int(text) if text.isdigit() else NUMBERS[text])
    named = [r for r in races if re.search(r'\b' + re.escape(r['name'].casefold()) + r'\b', text)]
    rounds.update(r['round'] for r in named)
    matches = [r for r in races if r['round'] in rounds]
    if len(rounds) != 1 or len(matches) != 1:
        raise Unavailable(clarify(season))
    return matches[0]
