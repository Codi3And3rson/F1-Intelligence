"""Comparison controls use only generated fixtures and never touch local practice."""
from pathlib import Path
from PySide6.QtWidgets import QWidget

from app.core.state import normalize
from app.workspaces.fp1_comparison import FP1Comparison
from app.workspaces.replay_lab import ReplayLab


def fixture_row(rid, fallback=False):
    def method(loss):
        return dict(metrics=dict(winner_log_loss=loss, winner_brier=.75, podium_brier=.1,
                                 ranked_probability_score=.2, rank_mae=1., top_pick_correct=1.),
                    win=[.6, .3, .1], rank=[1.5, 2., 2.5], podium=[1., 1., 1.])
    return dict(id=rid, date='2026-03-01', through='2025-12-01', covered=0 if fallback else 3,
                fallback='Missing practice' if fallback else None,
                drivers=['alpha', 'beta', 'gamma'], actual=[1, 3, 2],
                engine=method(2), recent=method(1.5), fp1=method(1.5 if fallback else 1))


def test_explicit_activation_and_scope(qtbot, tmp_path, monkeypatch):
    host = QWidget()
    qtbot.addWidget(host)
    host.settings = normalize(dict(project_location=str(tmp_path)))
    launches = []
    monkeypatch.setattr(FP1Comparison, 'start', lambda obj: launches.append(obj))
    lab = ReplayLab(host)
    assert not launches and lab.stage.currentData() == 'post_grid'
    lab.fp1_compare.click()
    view, = launches
    view.show_rows([fixture_row(1150), fixture_row(1151, True)])
    assert view.details.rowCount() == 1
    assert view.scores.item(2, 2).text() == '1'
    view.scope.setCurrentIndex(view.scope.findData('all'))
    assert view.details.rowCount() == 2
    assert view.scores.item(2, 2).text() == '1.25'
    view.open_race(1, 0)
    assert view.scope.currentData() == 1151 and view.details.rowCount() == 3
    assert 'Fallback' in view.note.text()
    view.reject()
    assert lab.stage.currentData() == 'post_grid' and not lab.reveal.isEnabled()


def test_missing_archive(qtbot, tmp_path):
    view = FP1Comparison(None, normalize(dict(project_location=str(tmp_path))))
    qtbot.addWidget(view)
    view.show_rows([fixture_row(1150, True)])
    assert view.scope.currentData() == 'all'
    assert 'No usable FP1' in view.status.text()
    assert view.scores.item(1, 2).text() == view.scores.item(2, 2).text()


def test_stage_selection(qtbot, tmp_path):
    from app.workspaces.stage_forecast import StageForecast
    settings = normalize(dict(project_location=str(tmp_path)))
    forecast = StageForecast(None, settings)
    qtbot.addWidget(forecast)
    assert not forecast.run.isEnabled() and not forecast.save.isEnabled()
    view = FP1Comparison(None, settings)
    qtbot.addWidget(view)
    row = fixture_row(1150)
    row.update(grid_engine=row['recent'], final_grid=row['fp1'], pace=row['recent'], timed=2)
    view.show_rows([row])
    for index, key in enumerate(('fp1', 'pace', 'final_grid'), 1):
        forecast.mode.setCurrentIndex(index)
        assert forecast.mode.currentData() == key and forecast.run.isEnabled()
        view.stage.setCurrentIndex(index-1)
        assert view.scores.item(2, 2).text() == str(row[key]['metrics']['winner_log_loss'])
        view.scope.setCurrentIndex(view.scope.findData(1150))
        assert view.details.rowCount() == 3
    assert 'Final grid' in view.context.text()
