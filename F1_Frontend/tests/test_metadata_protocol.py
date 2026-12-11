"""Optional history metadata cannot bypass the report boundary."""
import pytest
from app.services.engine import parse_report


def report():
    return {'kind':'history', 'races':[[1,2026,1,'2026-03-08','melbourne',None]], 'results':[], 'grids':[],
            'event_metadata':{'events':{'1':{'tyre_nomination':{'hard':'C3','medium':'C4','soft':'C5'},
                'sessions':[{'session':'Race','f1db_result_rows':22,'jolpica_entry_rows':None}],
                'coverage_status':'available'}}, 'sources':{}, 'availability':[], 'diagnostics':[]}}


@pytest.mark.parametrize('mutate', [
    lambda d:d.update(event_metadata=None),
    lambda d:d['event_metadata'].update(events=[]),
    lambda d:d['event_metadata'].update(diagnostics='bad'),
    lambda d:d['event_metadata'].update(availability=[{'future_use':[]}]),
    lambda d:d['event_metadata'].update(sources={'tyres':None}),
    lambda d:d['event_metadata']['events'].update({'999':{}}),
    lambda d:d['event_metadata']['events']['1'].update(tyre_nomination=[]),
    lambda d:d['event_metadata']['events']['1']['tyre_nomination'].update(hard=None),
    lambda d:d['event_metadata']['events']['1']['tyre_nomination'].update(published_at_utc=[]),
    lambda d:d['event_metadata']['events']['1'].update(sessions=None),
    lambda d:d['event_metadata']['events']['1']['sessions'][0].update(f1db_result_rows=True),
    lambda d:d['event_metadata']['events']['1']['sessions'][0].update(f1db_result_rows=float('nan')),
    lambda d:d['event_metadata']['events']['1']['sessions'][0].update(f1db_result_rows=-1),
    lambda d:d['event_metadata']['events']['1']['sessions'][0].update(openf1_telemetry={}),
])
def test_invalid_metadata_rejected_before_display(mutate):
    data=report();mutate(data)
    with pytest.raises(ValueError):parse_report(data,'history')


def test_valid_and_legacy_history_reports():
    data=report()
    assert parse_report(data,'history') is data
    del data['event_metadata']
    assert parse_report(data,'history') is data
