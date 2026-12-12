"""Offline, paired race replay. Never imports the card export or forecast UI."""
from collections import Counter, defaultdict
from dataclasses import replace

import numpy as np

from .cli import score
from .data import Entry
from .model import RatingModel, ranking_distribution

WINDOW = 8
SHRINK = 8
WEIGHT = .10


def snapshot(race, model, past):
    """The only target inputs are event identity, date and assumed driver/team membership."""
    if model.last_date and model.last_date >= race.date:
        raise ValueError('Training cutoff violated')
    drivers = []
    for entry in sorted(race.entries, key=lambda e:e.driver):
        prior = past.get(entry.driver, [])
        if any(r['date'] >= race.date for r in prior):
            raise ValueError('Target or future result in history')
        stint = []
        for r in reversed(prior):
            if r['constructor_id'] != entry.team:
                break
            stint.append(r)
        starts = [r for r in prior if r['started'] is True]
        current = [r for r in stint if r['started'] is True]
        cohort = ('rookie' if len(starts)<5 else 'transfer' if len(current)<5 and
                  len(stint)<len(prior) else 'established')
        pairs = [r for r in stint if r['race_teammate_comparable']][:WINDOW]
        evidence = [dict(race_id=r['race_id'], teammate_id=r['race_teammate'],
                         ahead=r['race_teammate_ahead']) for r in reversed(pairs)]
        balance = sum(1 if r['ahead'] else -1 for r in evidence)
        offset = WEIGHT * balance / (len(pairs)+SHRINK)
        reason = ('paired' if pairs else 'debut' if not prior else
                  'team_reset' if not stint else 'no_clean_pair')
        drivers.append(dict(driver_id=entry.driver,constructor_id=entry.team,cohort=cohort,
            baseline=model.recent.get(entry.driver,0.),prior_race_ids=[r['race_id'] for r in prior],
            prior_n=len(prior),start_ids=[r['race_id'] for r in starts],starts=len(starts),
            stint_start_ids=[r['race_id'] for r in reversed(current)],stint_starts=len(current),
            evidence=evidence,n=len(evidence),offset=offset,coverage=reason))
    return dict(race_id=race.id,date=race.date,training_through=model.last_date,drivers=drivers)


def distribution(snap, variant, seed, samples, temperature):
    means = np.array([r['baseline'] + (r['offset'] if variant else 0.) for r in snap['drivers']])
    return ranking_distribution(means,np.zeros((len(means),len(means))),seed+snap['race_id'],samples,temperature)


def summarize(rows, cohort=None):
    """For subgroups condition winner scores on the best finisher within that group."""
    entries = [e for r in rows for e in r['entries'] if not cohort or e['cohort']==cohort]
    out = dict(n=len(entries),coverage=dict(Counter(e['coverage'] for e in entries)),
               nonzero=sum(e['offset']!=0 for e in entries),
               rank_n=len({e["race_id"] for e in entries}),rank_race_ids=sorted({e['race_id'] for e in entries}))
    for key in ('baseline','variant'):
        losses, hits, ids, errors = [], [], [], []
        for row in rows:
            field = [e for e in row['entries'] if not cohort or e['cohort']==cohort]
            if field:
                errors.append(np.mean([abs(e[key]['expected']-e['rank']) for e in field]))
            if len(field)<2:
                continue
            p = np.array([e[key]['win'] for e in field])
            p /= p.sum()
            best = np.argmin([e['rank'] for e in field])
            top = np.isclose(p,p.max(),rtol=0,atol=1e-14)
            losses.append(-np.log(p[best]))
            hits.append(top[best]/top.sum())
            ids.append(row['race_id'])
        out.update(winner_race_ids=ids,winner_n=len(ids))
        out[key] = dict(winner_log_loss=float(np.mean(losses)) if losses else None,
                        top_pick_correct=float(np.mean(hits)) if hits else None,
                        rank_mae=float(np.mean(errors)) if errors else None)
    return out


def replay(races, history, seed=42, samples=8192):
    past = defaultdict(list)
    model = RatingModel()
    rows, snapshots, skipped = [], [], []
    for race in sorted(races,key=lambda r:(r.date,r.id)):
        if race.year>2026:
            break
        # Retain historical training eligibility. Evaluation uses only the assumed
        # entrant identities from results, never the grid or its ordering.
        roster = ([(d,t) for d,t,*_ in race.results] if race.year >= 2025 else
                  [(e.driver,e.team) for e in race.entries])
        race = replace(race, entries=tuple(Entry(d,t) for d,t in sorted(roster)))
        if not race.usable() or (model.last_date and model.last_date>=race.date):
            skipped.append(race.id)
            continue
        model.advance(race.year)
        if race.year>=2025 and model.races:
            snap = snapshot(race,model,past)
            snapshots.append(snap)
            forecasts = {key:distribution(snap,key=='variant',seed,samples,model.cfg.temperature)
                         for key in ('baseline','variant')}
            order = {d:i for d,_,i,*_ in race.results}
            actual = np.array([order[e.driver]-1 for e in race.entries])
            row = dict(race_id=race.id,date=race.date,entries=[],
                       **{key:score(p,actual) for key,p in forecasts.items()})
            for i,driver in enumerate(snap['drivers']):
                row['entries'].append(dict(race_id=race.id,rank=int(actual[i])+1,
                    **{k:driver[k] for k in ('driver_id','constructor_id','cohort','coverage','offset','n')},
                    **{key:dict(win=float(p[i,0]),expected=float(p[i]@np.arange(1,len(p)+1)))
                       for key,p in forecasts.items()}))
            rows.append(row)
        model.update(race)
        for e in race.entries:
            result = history[race.id,e.driver]
            if result['date']!=race.date or result['constructor_id']!=e.team or result['race_id']!=race.id:
                raise ValueError('Mismatched race evidence')
            past[e.driver].append(result)
    if not rows:
        raise ValueError('No matched races')
    return snapshots, dict(scope='Retrospective roster assumption. Diagnostic only, publication times unverified.',
        parameters=dict(seed=seed,samples=samples,weight=WEIGHT,window=WINDOW,shrink=SHRINK),
        race_count=len(rows), skipped=skipped, summary=summarize(rows),
        cohort_scope='Best finisher within cohort, normalized win probabilities with 2+ entrants. MAE uses full-field ranks.',
        cohorts={k:summarize(rows,k) for k in ('established','transfer','rookie')},races=rows)
