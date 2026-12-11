"""Reject malformed subprocess output before it reaches Qt widgets."""
import pytest

from app.services.engine import parse_report


def forecast():
    return {
        'kind':'forecast', 'training_through':'2025-12-01',
        'results':[
            {'driver':str(i),'team':'team','win':1/3,'podium':1.,
             'expected_position':2.,'position_probabilities':[1/3]*3,
             'separate_retirement_indicator_probability':.1}
            for i in range(3)
        ],
    }


@pytest.mark.parametrize('field',['win','podium','expected_position','separate_retirement_indicator_probability'])
@pytest.mark.parametrize('value',[float('nan'),float('inf'),float('-inf'),True,None,'0.5'])
def test_reject_nonfinite_or_nonnumeric_forecast_scalar(field,value):
    report=forecast();report['results'][0][field]=value
    with pytest.raises(ValueError,match='Invalid forecast values'):
        parse_report(report,'forecast')


@pytest.mark.parametrize('value',[None,{},'rows',[None]])
def test_malformed_forecast_results_raise_validation_error(value):
    report=forecast();report['results']=value
    with pytest.raises(ValueError):parse_report(report,'forecast')


@pytest.mark.parametrize('field',['driver','team','position_probabilities','win','podium','expected_position','separate_retirement_indicator_probability'])
def test_missing_forecast_fields_raise_validation_error(field):
    report=forecast();del report['results'][0][field]
    with pytest.raises(ValueError):parse_report(report,'forecast')


def test_boolean_position_probability_rejected_even_when_normalized():
    report=forecast()
    for i,row in enumerate(report['results']):
        row.update(position_probabilities=[j==i for j in range(3)],win=float(i==0),expected_position=i+1)
    with pytest.raises(ValueError,match='position distribution'):parse_report(report,'forecast')


def test_missing_forecast_cutoff_rejected():
    report=forecast();del report['training_through']
    with pytest.raises(ValueError,match='training cutoff'):parse_report(report,'forecast')


@pytest.mark.parametrize('field,value',[
    ('request',None),('request',[]),('source',None),('source','F1DB'),
    ('limitations',None),('limitations','Uncalibrated'),('limitations',[None]),
    ('samples',None),('samples',True),('samples',0),('samples',-1),('samples',512.0),
])
def test_malformed_optional_forecast_metadata_rejected(field,value):
    report=forecast();report[field]=value
    with pytest.raises(ValueError,match='Invalid forecast'):parse_report(report,'forecast')


def test_optional_forecast_metadata_can_be_omitted_or_valid():
    report=forecast()
    assert parse_report(report,'forecast') is report
    report.update(request={'date':'2026-01-01'},source={'attribution':'F1DB'},
                  limitations=['Uncalibrated probabilities.'],samples=512)
    assert parse_report(report,'forecast') is report


def test_backtest_checks_displayed_metrics():
    report={'kind':'backtest','evaluated':1,'summary':{'adaptive':{
        'winner_log_loss':1.,'winner_brier':.2,'ranked_probability_score':.1,
        'rank_mae':2.,'top_pick_correct':.5}}}
    assert parse_report(report,'backtest') is report
    report['summary']['adaptive']['winner_log_loss']=float('nan')
    with pytest.raises(ValueError,match='metrics'):parse_report(report,'backtest')
    del report['summary']['adaptive']['winner_log_loss']
    with pytest.raises(ValueError,match='metrics'):parse_report(report,'backtest')


def test_inspect_checks_count_and_attribution():
    report={'kind':'inspect','races':10,'usable':8,'latest':'2025-12-01','source':{'attribution':'F1DB'}}
    assert parse_report(report,'inspect') is report
    report['races']=True
    with pytest.raises(ValueError,match='coverage'):parse_report(report,'inspect')
    report['races']=10;del report['source']['attribution']
    with pytest.raises(ValueError,match='source'):parse_report(report,'inspect')


def test_history_shape_and_nullable_grid():
    report={'kind':'history','races':[[1,2025,1,'2025-03-01','circuit',None]],
            'results':[[1,'driver','team',1,'1']], 'grids':[[1,'driver','team',None]]}
    assert parse_report(report,'history') is report
    report['grids'][0][0]=[]
    with pytest.raises(ValueError,match='entrant'):parse_report(report,'history')


@pytest.mark.parametrize('field',['races','results','grids'])
def test_history_requires_all_row_collections(field):
    report={'kind':'history','races':[],'results':[],'grids':[]}
    del report[field]
    with pytest.raises(ValueError,match='history'):parse_report(report,'history')
