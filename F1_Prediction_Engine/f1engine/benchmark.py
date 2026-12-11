"""Opt-in stage benchmark. No changes to production Config, fitting or forecasts."""
import argparse
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path
import numpy as np
from .cli import baseline, provenance_fields, score, validate_history, write_report
from .data import Entry, load_races, read_source, sha256, validate_request
from .model import Config, RatingModel, ranking_distribution, validate_simulation

HOME = Path(__file__).resolve().parents[1]
PIN = 'v2026.23.0'
REGULATION_YEARS = (2017, 2022, 2026)
METRICS = ('winner_log_loss', 'top_pick_correct', 'rank_mae')

@dataclass(frozen=True)
class ShrinkageSpec:
    window_races: int = 8
    half_life_races: float = 4.0
    prior_races: float = 4.0
    transfer_retention: float = 0.25

    def __post_init__(self):
        if type(self.window_races) is not int or self.window_races < 1:
            raise ValueError('Positive integer window required')
        for name in ('half_life_races', 'prior_races'):
            v = getattr(self, name)
            if type(v) not in (int, float) or not np.isfinite(v) or v <= 0:
                raise ValueError('Positive finite '+name+' required')
        if type(self.transfer_retention) not in (int, float) or not np.isfinite(self.transfer_retention) or not 0 <= self.transfer_retention <= 1:
            raise ValueError('Invalid transfer retention')

class RecentEvidence:
    """Prior race participation only; no target outcomes or grids are accepted."""
    def __init__(self, spec=ShrinkageSpec()):
        self.spec = spec
        self.history = deque(maxlen=spec.window_races)
        self.year = None
        self.last_date = None

    def advance(self, year):
        if type(year) is not int or not 1 <= year <= 9999:
            raise ValueError('Invalid year')
        if self.year is not None:
            if year < self.year: raise ValueError('Cannot go backwards')
            if any(self.year < boundary <= year for boundary in REGULATION_YEARS):
                self.history.clear()
        self.year = year

    def update(self, race):
        if self.last_date is not None and race.date <= self.last_date:
            raise ValueError('Non-increasing evidence date')
        self.advance(race.year)
        self.history.append({e.driver:e.team for e in race.entries})
        self.last_date = race.date

    def exposure(self, entry):
        driver = team = tenure = 0.0
        current_tenure = True
        for age, participants in enumerate(reversed(self.history)):
            weight = 0.5 ** (age/self.spec.half_life_races)
            # At most one constructor exposure per weekend, not one per car.
            if entry.team in participants.values(): team += weight
            if entry.driver in participants:
                driver += weight
                if participants[entry.driver] != entry.team: current_tenure = False
                if current_tenure: tenure += weight
        effective_driver = self.spec.transfer_retention*driver + (1-self.spec.transfer_retention)*tenure
        return dict(driver_recent_exposure=driver, driver_current_tenure_exposure=tenure,
                    driver_effective_exposure=effective_driver, constructor_exposure=team,
                    driver_weight=effective_driver/(effective_driver+self.spec.prior_races),
                    constructor_weight=team/(team+self.spec.prior_races))

def shrink_prediction(model, entries, evidence):
    """Shrink driver/team means to entrant-field averages; keep covariance intact."""
    design = model.design(entries, use_grid=False)
    adjusted = model.mean.copy()
    driver_indices = [model.ids['d:'+e.driver] for e in entries]
    teams = sorted({e.team for e in entries})
    driver_average = float(model.mean[driver_indices].mean())
    team_average = float(np.mean([model.mean[model.ids['t:'+team]] for team in teams]))
    details = []
    for e in entries:
        exposure = evidence.exposure(e)
        d = model.ids['d:'+e.driver]; t = model.ids['t:'+e.team]
        adjusted[d] = driver_average + exposure['driver_weight']*(model.mean[d]-driver_average)
        adjusted[t] = team_average + exposure['constructor_weight']*(model.mean[t]-team_average)
        details.append(dict(driver=e.driver, constructor=e.team, **exposure,
                            original_driver_mean=float(model.mean[d]), adjusted_driver_mean=float(adjusted[d]),
                            original_constructor_mean=float(model.mean[t]), adjusted_constructor_mean=float(adjusted[t])))
    return design@adjusted, design@model.cov@design.T, details

def predict_stages(model, evidence, entries, seed, samples):
    # Strip BOTH target grid number and pit-lane status from every pre-grid call.
    roster = tuple(Entry(e.driver, e.team) for e in entries)
    m, c = model.predict(roster, False)
    cm, cc, detail = shrink_prediction(model, roster, evidence)
    pre = dict(control=ranking_distribution(m,c,seed,samples,model.cfg.temperature),
               recent_form=baseline(roster,model,'recent',seed,samples,False),
               sparse_shrinkage=ranking_distribution(cm,cc,seed,samples,model.cfg.temperature))
    gm, gc = model.predict(entries, True)
    post = dict(control=ranking_distribution(gm,gc,seed,samples,model.cfg.temperature),
                grid_only=baseline(entries,model,'grid',seed,samples,True))
    return {'pre_grid':pre, 'post_grid':post}, detail

def aggregate(rows):
    return {stage:{name:{metric:float(np.mean([r['metrics'][stage][name][metric] for r in rows]))
                        for metric in METRICS} for name in rows[0]['metrics'][stage]}
            for stage in ('pre_grid','post_grid')}

def paired_deltas(rows):
    # Sign convention: A minus B. Negative loss/error or positive accuracy favors A.
    comparisons = [('pre_grid','sparse_shrinkage','control'),
                   ('pre_grid','sparse_shrinkage','recent_form'),
                   ('post_grid','control','grid_only')]
    return {f'{stage}:{a}_minus_{b}':{metric:float(np.mean([
        r['metrics'][stage][a][metric]-r['metrics'][stage][b][metric] for r in rows]))
        for metric in METRICS} for stage,a,b in comparisons}

def benchmark(races, provenance, from_year=2023, to_year=2026, seed=42, samples=8192,
              spec=ShrinkageSpec()):
    validate_simulation(seed,samples)
    if type(from_year) is not int or type(to_year) is not int or not 2014 < from_year <= to_year <= 2026:
        raise ValueError('Require 2015-2026 evaluation interval for pinned benchmark')
    races = validate_history(races)
    if len({r.id for r in races}) != len(races): raise ValueError('Duplicate race IDs')
    model = RatingModel(Config()); evidence = RecentEvidence(spec)
    rows = []; skipped = []
    for race in races:
        if race.year > to_year: break
        if not race.usable() or (model.last_date is not None and race.date <= model.last_date):
            skipped.append(dict(race_id=race.id,date=race.date,reason='unusable roster/results or same-day ordering'))
            continue
        if race.year >= from_year:
            # Identical evaluation population in both stages. Missing official grids
            # are excluded from BOTH rather than manufacturing post-grid positions.
            try: validate_request({'date':race.date,'stage':'grid'},race.entries)
            except ValueError as error:
                skipped.append(dict(race_id=race.id,date=race.date,reason='shared-stage grid gate: '+str(error)))
                model.update(race); evidence.update(race)
                continue
        model.advance(race.year); evidence.advance(race.year)
        if race.year >= from_year:
            if not model.races: raise ValueError('No earlier training races')
            predictions, detail = predict_stages(model,evidence,race.entries,seed+race.id,samples)
            # Target results first consumed here, after every prediction is produced.
            mapping = {(d,t):rank-1 for d,t,rank,*_ in race.results}
            actual = np.array([mapping[e.driver,e.team] for e in race.entries])
            metrics = {stage:{name:{k:v for k,v in score(p,actual).items() if k in METRICS}
                              for name,p in methods.items()} for stage,methods in predictions.items()}
            rows.append(dict(race_id=race.id,year=race.year,date=race.date,
                             training_races=model.races,training_through=model.last_date,
                             per_race_seed=seed+race.id,entries=[asdict(e) for e in race.entries],
                             actual_rank=(actual+1).tolist(),metrics=metrics,
                             probabilities={stage:{name:p.tolist() for name,p in methods.items()}
                                            for stage,methods in predictions.items()},shrinkage=detail))
        # A single common control fit. Candidate changes only the prediction mean.
        model.update(race); evidence.update(race)
    if not rows: raise ValueError('No eligible races')
    cohorts = {}
    for label,first,last in [('historical_comparison_2023_2024',2023,2024),
                             ('previously_reviewed_diagnostics_2025_2026',2025,2026)]:
        subset = [r for r in rows if first <= r['year'] <= last]
        if subset: cohorts[label] = dict(races=len(subset),summary=aggregate(subset),paired_deltas=paired_deltas(subset))
    return dict(kind='stage_benchmark',schema_version=1,
                **provenance_fields(provenance,seed,samples,Config()),
                candidate_spec=asdict(spec),regulation_years=list(REGULATION_YEARS),
                from_year=from_year,to_year=to_year,evaluated=len(rows),skipped=skipped,
                common_race_ids=[r['race_id'] for r in rows],summary=aggregate(rows),paired_deltas=paired_deltas(rows),
                by_year={str(y):aggregate([r for r in rows if r['year']==y]) for y in sorted({r['year'] for r in rows})},
                cohorts=cohorts,races=rows,
                protocol=dict(control='Current uncalibrated default Config; no artifact selected or defaults changed',
                              recent_form='Existing EWMA centered finish-rank baseline: alpha=.25, default temperature=.30, existing annual/regime retention; no new tuning',
                              candidate='Only prediction-time driver/constructor mean shrinkage. Same historical fit, covariance, temperature and ranking simulation as control.',
                              chronology='Predict before update. All features from strictly earlier race dates except target roster and post-grid official starting assignments.',
                              stages='pre_grid hides grid AND pit-lane status; post_grid keeps original control and grid-only baseline',
                              historical_status='Retrospective actual-roster replay, NOT a true pre-weekend forecast. Snapshot revisions and roster publication are unverified.',
                              selection_bias='Roster/result agreement determines eligible races retrospectively. Same-race outcomes used for eligibility and scoring only, never prediction features.',
                              evaluation_status='2025-26 are previously reviewed diagnostics, not a fresh holdout. 2023-24 also previously examined; no fresh holdout claimed.',
                              metrics='Winner negative natural log probability; tie-fractional top-pick accuracy; mean absolute expected-finish-rank error against source display order including nonfinishers.',
                              promotion='No automatic promotion. Candidate requires separate review and prospective evidence.'))

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root',type=Path,default=HOME.parent)
    parser.add_argument('--from-year',type=int,default=2023)
    parser.add_argument('--to-year',type=int,default=2026)
    parser.add_argument('--seed',type=int,default=42)
    parser.add_argument('--samples',type=int,default=8192)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args(argv)
    db,provenance=read_source(args.data_root,HOME/'cache',PIN)
    report=benchmark(load_races(db),provenance,args.from_year,args.to_year,args.seed,args.samples)
    report['code_sha256']={p.name:sha256(p) for p in Path(__file__).parent.glob('*.py')}
    write_report(report,args.output)
    import json
    print(json.dumps(report['cohorts'],indent=2))

if __name__=='__main__': main()
