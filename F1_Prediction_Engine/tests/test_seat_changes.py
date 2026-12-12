from datetime import datetime, timezone

import pytest

from f1engine.seat_changes import as_of, notices


def at(time, records=None, race=1162):
    return as_of(race,datetime.fromisoformat(time).replace(tzinfo=timezone.utc),records=records)


def test_monza_cutoff_and_order():
    assert not at('2026-09-02T14:16:30')
    assert [r['incoming_driver_id'] for r in at('2026-09-02T14:17')]==['liam-lawson','yuki-tsunoda']
    assert not at('2026-10-01',race=1150)  # season notice is not an event assignment
    with pytest.raises(ValueError):
        as_of(1162,datetime(2026,9,3))


def test_late_correction_preserves_earlier_view():
    original = at('2026-09-03')[0]
    late = dict(original,id='late',supersedes=original['id'],incoming_driver_id='another',
                revision_published='2026-09-05T18:12Z',actual={'started':True})
    assert at('2026-09-04',[late,original])==[original]
    revised = at('2026-09-06',[late,original])
    assert len(revised)==1 and revised[0]['id']=='late' and 'actual' not in revised[0]
    del late['revision_published']
    assert at('2026-09-06',[late,original])==[original]


@pytest.mark.parametrize('patch',[dict(verified=False),dict(published=None),dict(published='2026-09-02'),
    dict(published='2026-09-02T14:16'),dict(published='invalid'),dict(source_url=None),
    dict(revision_published=None),dict(revision_published='2026-09-08T00:00Z')])
def test_missing_or_uncertain_evidence(patch):
    record = dict(at('2026-09-03')[0],**patch)
    assert not at('2026-09-06',[record])


def test_separate_practice_and_race():
    assert [r['scope'] for r in at('2026-10-31T14:59',race=1168)]==['FP1']
    assert len(at('2026-10-31T15:01',race=1168))==2
    vegas = at('2026-11-19',race=1170)
    assert {(r['incoming_driver_id'],r['scope']) for r in vegas}=={('ryo-hirakawa','FP1'),('rafael-camara','Race')}
    assert all('actual' not in r and 'recap' not in r for r in vegas)
    assert not at('2026-11-07',race=1169)


def test_unique_notice_ids():
    rows = notices()
    assert len({r['id'] for r in rows})==len(rows)==18
    assert all(r['source_url'].startswith('https://') and r['published'] for r in rows)
