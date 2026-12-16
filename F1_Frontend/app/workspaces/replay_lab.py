"""Replay Lab workspace inside the existing Advanced UI."""
from pathlib import Path

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QHeaderView,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)
from app.components.widgets import button, fill, label, table
from app.services import replay_lab as data


def title(text):
    return label(text,'heading')


def compact(table_widget):
    head = table_widget.horizontalHeader()
    head.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    head.setStretchLastSection(True)
    table_widget.verticalHeader().hide()
    return table_widget


class ProbabilityItem(QTableWidgetItem):
    def __init__(self,value):
        super().__init__(f'{value:.2%}')
        self.value=value
    def __lt__(self,other):
        return self.value<other.value if isinstance(other,ProbabilityItem) else super().__lt__(other)


class ReplayLab(QWidget):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.archive = None
        self.replays = ()
        self.archive_path = None
        self.receipt = None
        self.receipt_context = None
        self.activated_once = False
        self.season_showing = False
        self.setObjectName('replayLab')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18,16,18,16)
        layout.setSpacing(9)
        layout.addWidget(title('Replay Lab'))
        self.limit = label('Historical replay · actual lineups and grid revisions are not independently verified by cutoff. Not a live forecast.','muted')
        layout.addWidget(self.limit)

        bar = QHBoxLayout()
        self.open_button = button('Open saved benchmark…',self.choose_archive)
        bar.addWidget(self.open_button)
        self.stage = QComboBox()
        self.stage.setObjectName('replayLabStage')
        self.stage.setAccessibleName('Replay forecast stage')
        for key in ('post_grid','pre_grid'):
            self.stage.addItem(data.LABELS[key],key)
        self.stage.currentIndexChanged.connect(self.reset)
        bar.addWidget(self.stage)
        self.fp1_compare = button('Compare FP1 with results…', self.compare_fp1)
        self.fp1_compare.setObjectName('compareFP1')
        bar.addWidget(self.fp1_compare)
        bar.addStretch()
        layout.addLayout(bar)
        self.source = label('No benchmark open.','muted')
        layout.addWidget(self.source)
        self.status = label('')
        self.status.setObjectName('replayLabStatus')
        layout.addWidget(self.status)

        self.tabs = QTabWidget()
        self.tabs.setAccessibleName('Replay Lab views')
        layout.addWidget(self.tabs,1)
        self.race_view = QWidget()
        self.season_view = QWidget()
        self.tabs.addTab(self.race_view,'Race replay')
        self.tabs.addTab(self.season_view,'Season scorecard')

        rbox = QVBoxLayout(self.race_view)
        row = QHBoxLayout()
        self.event = QComboBox()
        self.event.setObjectName('replayLabRace')
        self.event.setAccessibleName('Select historical race')
        self.event.currentIndexChanged.connect(self.reset)
        row.addWidget(self.event,1)
        self.lock = button('Lock forecast for review',self.lock_forecast)
        self.lock.setObjectName('replayLabLock')
        row.addWidget(self.lock)
        self.reveal = button('Reveal actual result',self.reveal_result)
        self.reveal.setObjectName('replayLabReveal')
        row.addWidget(self.reveal)
        rbox.addLayout(row)
        self.inputs = label('','muted')
        rbox.addWidget(self.inputs)
        self.favorites = label('')
        rbox.addWidget(self.favorites)
        self.contender_note = label('', 'muted')
        rbox.addWidget(self.contender_note)
        self.forecasts = compact(table(['Driver','Constructor','Engine win','Baseline win','Engine finish','Baseline finish','Grid']))
        self.forecasts.setObjectName('replayLabForecasts')
        rbox.addWidget(self.forecasts,2)
        self.result_text = label('Actual result hidden.')
        self.result_text.setObjectName('replayLabOutcome')
        rbox.addWidget(self.result_text)
        self.actual = compact(table(['Actual finish','Driver','Constructor','Engine expected','Baseline expected']))
        self.actual.setObjectName('replayLabActual')
        self.actual.hide()
        rbox.addWidget(self.actual,1)

        sbox = QVBoxLayout(self.season_view)
        controls = QHBoxLayout()
        self.year = QComboBox()
        self.year.setObjectName('replayLabYear')
        self.year.setAccessibleName('Select season to score')
        self.year.currentIndexChanged.connect(self.clear_season)
        controls.addWidget(self.year)
        self.season_score = button('Score completed season',self.score_season)
        self.season_score.setObjectName('replayLabScoreSeason')
        controls.addWidget(self.season_score)
        controls.addStretch()
        sbox.addLayout(controls)
        self.season_text = label('Season results hidden until scored.','muted')
        sbox.addWidget(self.season_text)
        self.season_table = compact(table(['Method','Races','Winner picks','Winner log loss ↓','Rank error ↓','Top-five hits','95%-mass hits','Avg. 95% list']))
        self.season_table.setObjectName('replayLabSeason')
        self.season_table.setMaximumHeight(113)
        sbox.addWidget(self.season_table)
        self.rounds = compact(table(['Race','Date','Engine winner pick','Baseline winner pick',
                                     'Engine rank error','Baseline rank error','Engine log loss','Baseline log loss']))
        self.rounds.setObjectName('replayLabRounds')
        sbox.addWidget(self.rounds,1)
        sbox.addWidget(label('The 95% list uses the model’s own odds; it is not a guarantee of 95% accuracy. Ties at the boundary are included. A lower log loss means the actual winners got better probabilities.','muted'))

        self.reset()

    def compare_fp1(self):
        from app.workspaces.fp1_comparison import FP1Comparison
        dialog = FP1Comparison(self, self.host.settings)
        dialog.open()
        dialog.start()

    def activate(self):
        if self.activated_once:
            return
        self.activated_once = True
        path = (Path(self.host.settings['data_root'])/'F1_Prediction_Engine/outputs/stage-benchmark-2023-2026.json')
        if path.is_file():
            self.load(path)
        else:
            self.status.setText('Saved benchmark not found here. Use Open saved benchmark to select a local stage benchmark.')

    def choose_archive(self):
        path, _ = QFileDialog.getOpenFileName(self,'Open saved stage benchmark',
                    str(Path(self.host.settings['data_root'])),'Benchmark JSON (*.json)')
        if path:
            self.load(path)

    def load(self,path):
        self.archive = None
        self.archive_path = None
        self.replays = ()
        with QSignalBlocker(self.event), QSignalBlocker(self.year):
            self.event.clear()
            self.year.clear()
        self.source.setText('No benchmark open.')
        self.reset()
        try:
            archive = data.read_archive(path)
        except (OSError, UnicodeError, ValueError) as exc:
            self.status.setText(f'Cannot open or compare this benchmark: {exc}')
            return False
        self.archive = archive
        self.archive_path = Path(path)
        self.replays = archive.replays
        with QSignalBlocker(self.event), QSignalBlocker(self.year):
            for replay in self.replays:
                self.event.addItem(f'{data.event_title(replay.race_id)}  ·  {replay.event_date}',replay.race_id)
            years = sorted({r.year for r in self.replays},reverse=True)
            for year in years:
                self.year.addItem(str(year),year)
            abu = self.event.findData(1172)
            if abu >= 0:
                self.event.setCurrentIndex(abu)
            else:
                self.event.setCurrentIndex(len(self.replays)-1)
        self.source.setText(f'{self.archive_path.name}  ·  F1DB {archive.source_version}  ·  {archive.samples:,} simulations per race')
        self.source.setToolTip(f'Archive SHA-256: {archive.sha256}\nF1DB database SHA-256: {archive.source_hash}')
        self.reset()
        return True

    def selected(self):
        rid = self.event.currentData()
        return next((r for r in self.replays if r.race_id == rid),None)

    def clear_season(self,*_):
        self.season_showing = False
        self.season_table.setRowCount(0)
        self.rounds.setRowCount(0)
        self.season_text.setText('Season results hidden until scored.')
        self.season_score.setEnabled(self.archive is not None and self.year.currentData() is not None)

    def reset(self,*_):
        self.receipt = self.receipt_context = None
        self.reveal.setEnabled(False)
        self.actual.setRowCount(0)
        self.actual.hide()
        self.result_text.setText('Actual result hidden.')
        self.status.clear()
        self.status.setToolTip('')
        self.clear_season()
        r = self.selected()
        stage = self.stage.currentData()
        self.lock.setEnabled(self.archive is not None and r is not None and stage in data.STAGES)
        self.event.setEnabled(bool(self.replays))
        self.year.setEnabled(bool(self.replays))
        self.forecasts.setRowCount(0)
        self.inputs.clear()
        self.favorites.clear()
        self.contender_note.clear()
        if r is None or stage not in data.STAGES:
            return
        a,b = r.forecasts(stage)
        info = 'Recorded race roster only. No grid shown or used.' if stage=='pre_grid' else 'Recorded roster and starting grid. Grid revision timing is unverified.'
        self.inputs.setText(f'Training through {r.training_through} · {r.training_races} earlier races. {info}')
        names = []
        for m in (a,b):
            order = data.ordered_forecast(m)
            peak = m.grid[order[0]][0]
            picks = ', '.join(data.entrant_name(r.entries[i].driver) for i in order if abs(m.grid[i][0]-peak)<=data.TIE)
            names.append(f'{data.NAMES[m.key]}: {picks} {peak:.1%}')
        self.favorites.setText(' · '.join(names))
        indices = data.contenders(a,top_n=5)
        list_text = ', '.join(data.entrant_name(r.entries[i].driver) for i in indices)
        self.contender_note.setText(f'Engine contenders ({len(indices)}, ties included): {list_text}')
        ordered = data.ordered_forecast(a)
        self.forecasts.setRowCount(len(ordered))
        self.forecasts.setSortingEnabled(False)
        # Restore source order before inserting numeric probability sorting items.
        # fill() may have reapplied a sort from a previous race.
        self.forecasts.clearContents()
        for row,i in enumerate(ordered):
            e=r.entries[i]
            values=(data.entrant_name(e.driver),data.entrant_name(e.constructor),a.grid[i][0],b.grid[i][0],
                    round(data.expected_position(a.grid[i]),2),round(data.expected_position(b.grid[i]),2),
                    ('Pit lane' if e.grid_status=='pit_lane' else e.grid) if stage=='post_grid' else None)
            for col,value in enumerate(values):
                if col in (2,3):item=ProbabilityItem(value)
                else:
                    item=QTableWidgetItem()
                    item.setData(Qt.ItemDataRole.DisplayRole,value if value is not None else '')
                self.forecasts.setItem(row,col,item)
        self.forecasts.setSortingEnabled(True)
        self.forecasts.sortItems(2,Qt.SortOrder.DescendingOrder)
        self.forecasts.setColumnHidden(6,stage!='post_grid')
        self.forecasts.setHorizontalHeaderLabels(
            ['Driver','Constructor','Engine win',f'{data.NAMES[b.key]} win','Engine finish','Baseline finish','Grid'])

    def lock_forecast(self):
        r = self.selected()
        stage = self.stage.currentData()
        if self.archive is None or r is None or self.receipt is not None:
            return
        try:
            manifest = data.stage_manifest(self.archive,r,stage)
            receipt = data.save_lock(self.host.state_dir/'replay-lab'/'locks',manifest)
        except (ValueError,OSError) as exc:
            self.status.setText(f'Could not save this review. Results remain hidden: {exc}')
            return
        self.receipt = receipt
        self.receipt_context = (self.archive.sha256,r.race_id,stage)
        self.lock.setEnabled(False)
        self.reveal.setEnabled(True)
        self.status.setText('Forecast locked. You can reveal the actual result now.')
        self.status.setToolTip(str(receipt))

    def reveal_result(self):
        r = self.selected()
        stage = self.stage.currentData()
        if (self.archive is None or r is None or self.receipt is None or
                self.receipt_context != (self.archive.sha256,r.race_id,stage)):
            return
        try:
            data.verify_lock(self.receipt,data.stage_manifest(self.archive,r,stage))
            result,scores = self.archive.reveal(r,stage)
        except (ValueError,OSError) as exc:
            self.status.setText(str(exc))
            return
        winner=data.entrant_name(r.entries[result.index(1)].driver)
        a,b=r.forecasts(stage)
        idx=result.index(1)
        self.result_text.setText(f'Actual winner: {winner} · Win odds {a.grid[idx][0]:.2%} engine / {b.grid[idx][0]:.2%} baseline · Rank error {scores[0].rank_mae:.2f} / {scores[1].rank_mae:.2f}')
        fill(self.actual,[(result[i],data.entrant_name(r.entries[i].driver),data.entrant_name(r.entries[i].constructor),
                          round(data.expected_position(a.grid[i]),2),round(data.expected_position(b.grid[i]),2))
                          for i in sorted(range(len(result)),key=lambda i:result[i])])
        self.actual.sortItems(0,Qt.SortOrder.AscendingOrder)
        self.actual.show()
        self.reveal.setEnabled(False)
        self.status.setText('Result revealed. Archived scores reconciled.')

    def score_season(self):
        year = self.year.currentData()
        stage = self.stage.currentData()
        if self.archive is None or year is None:
            return
        self.clear_season()
        try:
            rows, rounds = data.season_review(self.archive,year,stage)
        except ValueError as exc:
            self.season_text.setText(f'Scorecard withheld: {exc}')
            return
        skips = [f'{date}: {reason}' for date,reason in self.archive.exclusions if date.startswith(f'{year}-')]
        count = rows[0]["races"]
        word = "race" if count==1 else "races"
        self.season_text.setText(f'{year} · {data.LABELS[stage]} · {count} matched {word}. {len(skips)} archived exclusions.')
        self.season_text.setToolTip('\n'.join(skips))
        fill(self.season_table,[
            (data.NAMES[r['method']],r['races'],f"{r['picks']:g}/{r['races']}",round(r['log_loss'],3),round(r['rank_mae'],3),
             f"{r['top_five']}/{r['races']}",f"{r['shortlist95']}/{r['races']}",round(r['shortlist95_size'],2)) for r in rows
        ])
        self.season_table.setSortingEnabled(False)
        self.season_table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Interactive)
        self.season_table.setColumnWidth(0,148)
        def picked(score):
            return 'Correct' if score.credit==1 else 'Miss' if score.credit==0 else f'Tied ({score.credit:.2f} credit)'
        fill(self.rounds,[(data.event_title(r.race_id),r.event_date,picked(a),picked(b),
                           round(a.rank_mae,2),round(b.rank_mae,2),round(a.log_loss,3),round(b.log_loss,3))
                           for r,(a,b) in rounds])
        self.rounds.sortItems(1,Qt.SortOrder.AscendingOrder)
        self.rounds.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Interactive)
        self.rounds.setColumnWidth(0,138)
        self.season_showing=True
