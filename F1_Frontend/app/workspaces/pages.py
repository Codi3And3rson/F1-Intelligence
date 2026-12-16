import json
from datetime import date
from PySide6.QtCore import Qt, QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLineEdit,
    QMessageBox, QProgressBar, QScrollArea, QSpinBox, QSplitter, QTabWidget,
    QTableView, QTableWidgetItem, QVBoxLayout, QWidget,
)
from app.components.widgets import label, table, fill, button, text_area
from app.components.comparison import Comparison
from app.components.driver_form import DriverForm
from app.components.distribution import PositionDistribution
from app.components.pagination import PaginatedTableModel
from app.components.event_details import EventDetails
from app.core.state import validate_request,read_json

class Overview(QWidget):
    def __init__(self,w):
        super().__init__();l=QVBoxLayout(self);l.addWidget(label('Command Centre','heading'));l.addWidget(label('Local race intelligence · Standalone prediction engine'))
        l.addWidget(label('ENGINE STATUS','subheading'));self.status=label('Not inspected');l.addWidget(self.status)
        row=QHBoxLayout();row.addWidget(button('Inspect database',lambda:w.start_task('inspect')));row.addWidget(button('Open predictions',lambda:w.open_page('Prediction Centre')));row.addWidget(button('Browse history',lambda:w.open_page('Historical Explorer')));l.addLayout(row)
        l.addWidget(label('LATEST FORECAST','subheading'));self.forecast=label('No forecast generated in this session.');l.addWidget(self.forecast);l.addWidget(label('VALIDATION','subheading'));self.validation=label('No backtest loaded.');l.addWidget(self.validation);l.addWidget(label('Current engine supports statistical ranking only. Telemetry, tyre, weather and physical strategy models are not implemented.'));l.addStretch()

class Predictions(QWidget):
    def __init__(self,w):
        super().__init__();self.window=w
        l=QVBoxLayout(self)
        l.addWidget(label('Prediction Centre','heading'))
        actions=QHBoxLayout()
        self.edit_button=button('Hide request',self.toggle_editor)
        actions.addWidget(self.edit_button)
        actions.addWidget(button('Optional stages…', self.optional_stages))
        actions.addStretch()
        self.export_button=button('Export report',lambda:w.export_report('forecast'))
        self.export_button.setEnabled(False)
        actions.addWidget(self.export_button)
        self.run_button=button('Run forecast',lambda:w.start_task('forecast'))
        self.run_button.setProperty('primary',True)
        actions.addWidget(self.run_button)
        l.addLayout(actions)

        self.editor=QWidget()
        editor_layout=QVBoxLayout(self.editor)
        editor_layout.setContentsMargins(0,0,0,0)
        l.addWidget(self.editor,1)
        r=QHBoxLayout()
        r.addWidget(label('Race date'))
        self.date=QLineEdit('')
        self.date.setAccessibleName('Race date')
        self.date.setPlaceholderText('YYYY-MM-DD')
        self.date.setMaximumWidth(150)
        r.addWidget(self.date)
        r.addWidget(label('Forecast stage'))
        self.stage=QComboBox()
        self.stage.setAccessibleName('Forecast stage')
        self.stage.addItem('Starting grid','grid')
        self.stage.addItem('Entrant roster','roster')
        r.addWidget(self.stage)
        r.addStretch()
        editor_layout.addLayout(r)
        self.stage_help=label('')
        editor_layout.addWidget(self.stage_help)
        self.entries=table(['Driver ID','Constructor ID','Grid / Pit lane / Unknown']);self.entries.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked|QAbstractItemView.EditTrigger.EditKeyPressed|QAbstractItemView.EditTrigger.AnyKeyPressed);self.entries.setSortingEnabled(False);self.entries.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.entries.setRowCount(3);self.entries.setMinimumHeight(100);editor_layout.addWidget(self.entries)
        r=QHBoxLayout();r.addWidget(button('Add entrant',self.add));r.addWidget(button('Remove selected',self.remove));r.addStretch();r.addWidget(button('Load request JSON',self.load));editor_layout.addLayout(r)
        self.request_feedback=label('')
        editor_layout.addWidget(self.request_feedback)
        self.details=label('No forecast available.','subheading')
        l.addWidget(self.details)
        self.report_tabs=QTabWidget();l.addWidget(self.report_tabs,1)
        summary=QWidget();summary_layout=QVBoxLayout(summary);summary_layout.setContentsMargins(0,0,0,0)
        self.results=table(['Driver','Constructor','Win %','Podium %','Expected rank','Retirement indicator %']);summary_layout.addWidget(self.results,2)
        for column,width in enumerate((180,140,85,85,110,190)):self.results.setColumnWidth(column,width)
        self.results.sortItems(4,Qt.SortOrder.AscendingOrder)
        self.report_tabs.addTab(summary,'Summary')
        self.event_id = None
        self.date.textChanged.connect(self.clear_event_id)
        self.comparison = Comparison(w)
        self.report_tabs.addTab(self.comparison, 'Comparison')
        distribution=QWidget();distribution_layout=QVBoxLayout(distribution)
        distribution_layout.addWidget(label('Position probability (%) · Brighter cells indicate higher probability. Hover a cell for its precise value.'))
        self.distribution=PositionDistribution();distribution_layout.addWidget(self.distribution)
        distribution_layout.addWidget(label('Rows and columns each sum to 100% before rounding. Positions follow source classification order, including nonfinishers.'))
        self.report_tabs.addTab(distribution,'Position probabilities')
        chart_page=QWidget();chart_layout=QVBoxLayout(chart_page)
        self.chart_key=label('No forecast available.');chart_layout.addWidget(self.chart_key)
        chart_scroll=QScrollArea()
        chart_scroll.setWidgetResizable(True)
        chart_content=QWidget()
        self.chart_rows=QVBoxLayout(chart_content)
        self.chart_rows.addStretch()
        chart_scroll.setWidget(chart_content)
        chart_layout.addWidget(chart_scroll,1)
        self.report_tabs.addTab(chart_page,'Win probabilities')
        source_page=QWidget()
        source_layout=QVBoxLayout(source_page)
        self.report_details=text_area()
        source_layout.addWidget(self.report_details)
        self.raw_source=text_area()
        self.raw_source.hide()
        source_layout.addWidget(self.raw_source)
        self.raw_button=button('Show source JSON',self.toggle_raw_source)
        self.raw_button.setEnabled(False)
        source_layout.addWidget(self.raw_button,alignment=Qt.AlignmentFlag.AlignLeft)
        self.report_tabs.addTab(source_page,'Source and limitations')
        for signal in (self.date.textChanged,self.stage.currentIndexChanged,self.entries.itemChanged):
            signal.connect(self.request_changed)
        self.set_editor_visible(True)
        self.update_request_feedback()

    def optional_stages(self):
        from app.workspaces.stage_forecast import StageForecast
        StageForecast(self, self.window.settings).open()

    def set_editor_visible(self,visible):
        self.editor.setVisible(visible)
        self.details.setVisible(not visible)
        self.report_tabs.setVisible(not visible)
        if visible:
            self.edit_button.setText('View report' if self.export_button.isEnabled() else 'Hide request')
        else:
            self.edit_button.setText('Edit request')

    def toggle_editor(self):
        self.set_editor_visible(self.editor.isHidden())

    def toggle_raw_source(self):
        visible=self.raw_source.isHidden()
        self.raw_source.setVisible(visible)
        self.raw_button.setText('Hide source JSON' if visible else 'Show source JSON')

    def update_request_feedback(self):
        roster=self.stage.currentData()=='roster'
        self.stage_help.setText('Uses entrant IDs and ignores starting positions.' if roster else
                                'Assign each entrant a numbered slot or Pit lane. Use Entrant roster if a slot is unknown.')
        try:
            race_date=self.date.text().strip()
            try:
                canonical_date=date.fromisoformat(race_date).isoformat()
            except ValueError:
                canonical_date=None
            if canonical_date!=race_date:
                raise ValueError('Enter a race date in YYYY-MM-DD format')
            self.request()
        except ValueError as error:
            self.request_feedback.setText(str(error))
        else:
            self.request_feedback.clear()
        self.request_feedback.setVisible(bool(self.request_feedback.text()))
        self.sync_run_button()

    def sync_run_button(self):
        self.run_button.setEnabled(not self.request_feedback.text() and self.window.process is None)

    def request_changed(self,*_):
        self.window.mark_dirty()
        self.update_request_feedback()

    def add(self):
        self.entries.insertRow(self.entries.rowCount())
        self.request_changed()
    def remove(self):
        for r in sorted({i.row() for i in self.entries.selectedIndexes()},reverse=True):self.entries.removeRow(r)
        self.request_changed()
    def clear_event_id(self, *_):
        self.event_id = None

    def request(self,strict=True):
        rows=[]
        for i in range(self.entries.rowCount()):
            vals=[self.entries.item(i,j).text().strip() if self.entries.item(i,j) else '' for j in range(3)]
            if not any(vals):continue
            status='pit_lane' if vals[2].casefold() in ('pl','pit lane') else None
            try:g=None if status or vals[2].casefold() in ('','unknown') else int(vals[2])
            except ValueError:
                if strict:raise ValueError('Grid values must be numbered slots, Pit lane (PL), or Unknown')
                g=vals[2]
            entry={'driver':vals[0],'team':vals[1],'grid':g}
            if status:entry['grid_status']=status
            rows.append(entry)
        obj={'date':self.date.text().strip(),'stage':self.stage.currentData(),'entries':rows}
        if self.event_id is not None:
            obj['event_id'] = self.event_id
        return validate_request(obj) if strict else obj
    def set_request(self,obj,show_editor=True):
        self.set_editor_visible(show_editor)
        event_id = obj.get('event_id')
        self.event_id = event_id if type(event_id) is int and event_id > 0 else None
        rows=obj.get('entries',[])
        with QSignalBlocker(self.date),QSignalBlocker(self.stage),QSignalBlocker(self.entries):
            self.date.setText(str(obj.get('date','')))
            self.stage.setCurrentIndex(max(0,self.stage.findData(obj.get('stage','grid'))))
            self.entries.setRowCount(max(3,len(rows)))
            for i in range(self.entries.rowCount()):
                entry=rows[i] if i<len(rows) else {}
                grid=entry.get('grid')
                if entry.get('grid_status')=='pit_lane':
                    grid_text='Pit lane'
                elif grid is None:
                    grid_text='Unknown' if entry else ''
                else:
                    grid_text=str(grid)
                for j,value in enumerate((entry.get('driver',''),entry.get('team',''),grid_text)):
                    self.entries.setItem(i,j,QTableWidgetItem(str(value)))
        self.request_changed()
    def load(self):
        p=QFileDialog.getOpenFileName(self,'Open request','','JSON (*.json)')[0]
        if p:
            try:self.set_request(validate_request(read_json(p)))
            except Exception as e:QMessageBox.warning(self,'Request',str(e))
    def show_report(self,obj):
        self.comparison.set_report(obj)
        rows=obj['results'];fill(self.results,[[r['driver'],r['team'],round(100*r['win'],3),round(100*r['podium'],3),round(r['expected_position'],3),round(100*r['separate_retirement_indicator_probability'],3)] for r in rows])
        self.distribution.show_results(rows)
        request=obj.get('request',{});source=obj.get('source',{})
        stage=obj.get('stage',request.get('stage'))
        stage_name={'grid':'Starting grid','roster':'Entrant roster'}.get(stage,'Stage unspecified')
        self.details.setText(f"{request.get('date','Date unspecified')} · {stage_name} · trained through {obj.get('training_through')} · {obj.get('samples'):,} samples · Uncalibrated")
        notes=[source.get('attribution',''),obj.get('validation_scope',''),obj.get('retirement_note',''),*obj.get('limitations',[])]
        fields={'source_id':'Source ID','version':'Release','license':'License','url':'Source URL',
                'published_at_utc':'Published (UTC)','retrieved_at_utc':'Retrieved (UTC)'}
        provenance='\n'.join(f'{title} — {source[key]}' for key,title in fields.items() if source.get(key))
        self.report_details.setPlainText('\n\n'.join(str(note) for note in [*notes,provenance] if note))
        self.raw_source.setPlainText(json.dumps(source,indent=2))
        self.raw_button.setEnabled(True)
        self.export_button.setEnabled(True)
        self.clear_chart()
        self.chart_key.setText('Win probability · bars use a 0–100% scale')
        for row in sorted(rows,key=lambda row:row['win'],reverse=True):
            driver=row['driver']
            probability=row['win']*100
            chart_row=QWidget()
            chart_layout=QHBoxLayout(chart_row)
            chart_layout.setContentsMargins(0,0,0,0)
            name=label(driver.replace('-',' ').title())
            name.setMinimumWidth(180)
            name.setToolTip(f"{driver} · {row['team']}")
            chart_layout.addWidget(name)
            bar=QProgressBar()
            bar.setRange(0,100_000)
            bar.setValue(round(probability*1000))
            bar.setTextVisible(False)
            bar.setAccessibleName(f'{name.text()} win probability')
            bar.setToolTip(f'{probability:.8g}%')
            chart_layout.addWidget(bar,1)
            value=label(f'{probability:.2f}%' if not 0<probability<.01 else '<0.01%')
            value.setMinimumWidth(65)
            value.setAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
            chart_layout.addWidget(value)
            self.chart_rows.insertWidget(self.chart_rows.count()-1,chart_row)
        self.report_tabs.setCurrentIndex(0)
        draft=self.request(False)
        self.set_editor_visible(bool(draft['entries']) and request!=draft)

    def clear_chart(self):
        while self.chart_rows.count()>1:
            item=self.chart_rows.takeAt(0)
            item.widget().hide()
            item.widget().deleteLater()

    def clear_report(self,message='No forecast available.'):
        self.comparison.set_report(None)
        self.results.setRowCount(0);self.distribution.clear_report();self.report_details.clear();self.details.setText(message);self.chart_key.setText(message)
        self.clear_chart()
        self.raw_source.clear()
        if not self.raw_source.isHidden():
            self.toggle_raw_source()
        self.raw_button.setEnabled(False)
        self.export_button.setEnabled(False)
        self.set_editor_visible(True)

class Laboratory(QWidget):
    def __init__(self,w):
        super().__init__();l=QVBoxLayout(self);l.addWidget(label('Mathematical Laboratory','heading'));l.addWidget(label('Retrospective event-order verification; historical publication cutoffs are not certified.'))
        r=QHBoxLayout();self.start=QSpinBox();self.start.setRange(2015,2100);self.start.setValue(2025);self.end=QSpinBox();self.end.setRange(2015,2100);self.end.setValue(2026);self.stage=QComboBox();self.stage.addItems(['grid','roster']);r.addWidget(label('From'));r.addWidget(self.start);r.addWidget(label('To'));r.addWidget(self.end);r.addWidget(self.stage);r.addWidget(button('Run backtest',lambda:w.start_task('backtest')));r.addWidget(button('Export report',lambda:w.export_report('backtest')));l.addLayout(r)
        self.results=table(['Model','Winner log loss','Brier','Ranked probability score','Rank MAE','Top pick %'])
        for column,width in enumerate((120,140,90,190,110,110)):self.results.setColumnWidth(column,width)
        l.addWidget(self.results);self.note=label('No backtest loaded.');l.addWidget(self.note)
    def show_report(self,d):
        fill(self.results,[[k,*[round(v[m],5) for m in ('winner_log_loss','winner_brier','ranked_probability_score','rank_mae')],round(100*v['top_pick_correct'],2)] for k,v in d['summary'].items()]);self.note.setText(f"{d.get('evaluated')} evaluated races · {d.get('from_year','unspecified')}–{d.get('to_year','unspecified')} · {d.get('stage','unspecified')} stage. {d.get('validation_scope','')}")

class Historical(QWidget):
    history_loaded = Signal(object)

    def __init__(self,w,mode):
        super().__init__()
        self.window=w;self.mode=mode;self.data=None
        l=QVBoxLayout(self);l.addWidget(label(mode,'heading'))
        if mode == 'Driver Intelligence':
            self.views = QTabWidget()
            l.addWidget(self.views, 1)
            records = QWidget()
            self.views.addTab(records, 'Historical records')
            self.form = DriverForm(lambda: w.settings['driver_form_path'])
            self.views.addTab(self.form, '2026 Form')
            l = QVBoxLayout(records)
        l.addWidget(label('Read-only F1DB source records. Source IDs are preserved; no causal attribution is implied.'))
        filters=QHBoxLayout()
        self.year=QComboBox();self.year.addItem('All seasons')
        self.search=QLineEdit();self.search.setPlaceholderText('Search all matching rows / IDs / dates')
        filters.addWidget(self.year);filters.addWidget(self.search,1)
        filters.addWidget(button('Load historical data',lambda:w.start_task('history')));l.addLayout(filters)
        races=mode in ('Historical Explorer','Circuit Intelligence')
        self.headers=['Race ID','Season','Round','Date','Circuit','Layout'] if races else ['Race ID','Season','Date','Driver','Constructor','Result order','Status']
        self.model=PaginatedTableModel(self.headers,self)
        self.results=QTableView();self.results.setModel(self.model)
        self.results.setAccessibleName(mode+' historical records')
        self.results.setAlternatingRowColors(True)
        self.results.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.results.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.results.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.results.horizontalHeader().setStretchLastSection(True)
        widths=(80,80,70,110,190,190) if races else (80,80,110,180,140,100,100)
        for column,width in enumerate(widths):self.results.setColumnWidth(column,width)
        self.results.horizontalHeader().setSortIndicator(3 if races else 2,Qt.SortOrder.AscendingOrder)
        self.results.setSortingEnabled(True)
        if mode=='Historical Explorer':
            self.event_details=EventDetails()
            self.create_forecast=button('Create forecast',self.use_grid)
            self.create_forecast.setProperty('primary',True)
            self.create_forecast.setEnabled(False)
            self.event_details.event_header.addWidget(self.create_forecast)
            self.history_splitter=QSplitter(Qt.Orientation.Vertical)
            self.history_splitter.addWidget(self.results);self.history_splitter.addWidget(self.event_details)
            self.history_splitter.setSizes([220,420]);l.addWidget(self.history_splitter,1)
            self.results.selectionModel().currentRowChanged.connect(self.show_event_details)
            self.model.modelReset.connect(self.show_event_details)
        else:l.addWidget(self.results)
        controls=QHBoxLayout()
        self.first_page=button('First',lambda:self.model.set_page(0))
        self.previous_page=button('Previous',lambda:self.model.set_page(self.model.current_page-1))
        self.next_page=button('Next',lambda:self.model.set_page(self.model.current_page+1))
        self.last_page=button('Last',lambda:self.model.set_page(self.model.page_count-1))
        for control in (self.first_page,self.previous_page,self.next_page,self.last_page):controls.addWidget(control)
        self.page_label=label('Page 0 of 0');controls.addWidget(self.page_label);controls.addStretch()
        controls.addWidget(label('Rows per page'))
        self.page_size=QComboBox();self.page_size.setAccessibleName('Rows per page')
        self.page_size.addItems(['50','100','250','500']);self.page_size.setCurrentText('100')
        self.page_size.currentTextChanged.connect(lambda value:self.model.set_page_size(int(value)))
        controls.addWidget(self.page_size);l.addLayout(controls)
        self.note=label('Not loaded.');l.addWidget(self.note)
        self.model.page_changed.connect(self.update_pagination)
        self.year.currentTextChanged.connect(self.refresh);self.search.textChanged.connect(self.refresh)
        self.update_pagination()

    def update_pagination(self):
        total=self.model.total_rows;page=self.model.current_page
        self.page_label.setText(f'Page {page+1 if total else 0:,} of {self.model.page_count:,}')
        self.first_page.setEnabled(page>0);self.previous_page.setEnabled(page>0)
        more=page+1<self.model.page_count
        self.next_page.setEnabled(more);self.last_page.setEnabled(more)
        if self.data is not None:
            start=self.model.offset+1 if total else 0;end=self.model.offset+self.model.rowCount()
            self.note.setText(f'Rows {start:,}–{end:,} of {total:,} matching rows. F1DB CC BY 4.0; retrospective release.')

    def set_data(self,d):
        self.data=d;current=self.year.currentText();self.year.blockSignals(True)
        if self.mode=='Historical Explorer':
            self.event_details.set_metadata(d.get('event_metadata'))
            self.history_loaded.emit(d)
        self.year.clear();self.year.addItem('All seasons')
        self.year.addItems([str(y) for y in sorted({r[1] for r in d['races']},reverse=True)])
        self.year.setCurrentText(current if self.year.findText(current)>=0 else 'All seasons')
        self.year.blockSignals(False);self.refresh()

    def refresh(self,*_):
        if self.data is None:return
        year=self.year.currentText();q=self.search.text().strip().casefold();race={r[0]:r for r in self.data['races'] if year=='All seasons' or str(r[1])==year}
        if self.mode in ('Historical Explorer','Circuit Intelligence'):rows=list(race.values())
        else:rows=[[r[0],race[r[0]][1],race[r[0]][3],r[1],r[2],r[3],r[4]] for r in self.data['results'] if r[0] in race]
        rows=[r for r in rows if not q or q in ' '.join(map(str,r)).casefold()]
        self.model.set_rows(rows)

    def show_event_details(self,*_):
        if self.mode!='Historical Explorer':return
        index=self.results.currentIndex()
        selected=self.model.row_values(index.row()) if index.isValid() else None
        self.event_details.set_event(selected)
        has_grid=selected is not None and any(row[0]==selected[0] for row in self.data['grids'])
        self.create_forecast.setEnabled(has_grid)
        self.create_forecast.setToolTip('Create a retrospective forecast from this recorded grid.' if has_grid else
                                        'Select an event with a recorded starting grid.')

    def use_grid(self):
        index=self.results.currentIndex()
        if self.data is None or not index.isValid():return
        selected=self.model.row_values(index.row())
        if selected is None:return
        rid=selected[0];r=next(r for r in self.data['races'] if r[0]==rid)
        grid=[]
        for a in self.data['grids']:
            if a[0]!=rid:continue
            entry={'driver':a[1],'team':a[2],'grid':a[3] if a[3] and a[3]>0 else None}
            if len(a)>4 and a[4]=='PL':entry['grid_status']='pit_lane'
            grid.append(entry)
        if not grid:
            self.window.statusBar().showMessage('No recorded starting grid is available for this event.');return
        stage='grid' if all(e['grid'] is not None or e.get('grid_status')=='pit_lane' for e in grid) else 'roster'
        try:request=validate_request({'event_id':rid,'date':r[3],'stage':stage,'entries':grid})
        except ValueError as e:
            self.window.statusBar().showMessage('This recorded grid cannot be used for a forecast: '+str(e));return
        self.window.predictions.set_request(request);self.window.open_page('Prediction Centre')
        note='Unknown positions: roster stage ignores all grid assignments. ' if stage=='roster' else ('Pit-lane entrants receive no numbered-grid adjustment. ' if any(e.get('grid_status')=='pit_lane' for e in grid) else '')
        self.window.statusBar().showMessage(note+'Historical request: publication time and grid revisions are not independently verified.')

class Registry(QWidget):
    def __init__(self,w):
        super().__init__();self.window=w;l=QVBoxLayout(self);l.addWidget(label('Data Registry','heading'));l.addWidget(label('Acquisition manifest claims, not independent verification. The engine verifies the selected F1DB archive on use.'));l.addWidget(button('Refresh acquisition manifests',self.refresh));self.results=table(['Source','Status','License','Version','Path']);l.addWidget(self.results);self.note=label('Not loaded.');l.addWidget(self.note)
    def refresh(self):
        from pathlib import Path
        rows=[];errors=[]
        for p in sorted((Path(self.window.settings['data_root'])/'MANIFESTS').glob('F1-SRC-*.json')):
            try:
                d=read_json(p)
                if not isinstance(d,list):raise ValueError('Not a record list')
                for r in d:rows.append([r.get(k,'') for k in ('source_id','status','license','version','local_path')])
            except Exception as e:errors.append(p.name+': '+str(e))
        fill(self.results,rows);self.note.setText(f'{len(rows)} manifest entries. '+('Read errors: '+'; '.join(errors) if errors else 'No manifest read errors.'))

class Future(QWidget):
    def __init__(self,title,description,requirements):
        super().__init__();l=QVBoxLayout(self);l.addWidget(label(title,'heading'));l.addWidget(label('NOT AVAILABLE IN ENGINE v0.1.0','subheading'));l.addWidget(label(description));l.addWidget(label('Implementation requirements','subheading'))
        for r in requirements:l.addWidget(label('• '+r))
        l.addStretch()
