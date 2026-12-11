import json
from datetime import date
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QComboBox,QSpinBox,QTableWidgetItem,QPlainTextEdit,QSplitter,QFileDialog,QMessageBox,QHeaderView,QAbstractItemView,QTabWidget,QTableView)
from app.components.widgets import page,label,table,fill,button,text_area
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
        super().__init__();self.window=w;l=QVBoxLayout(self);l.addWidget(label('Prediction Centre','heading'));l.addWidget(label('Supply verified entrant IDs and the prediction cutoff. Ranking distributions are uncalibrated; not a physical race simulation.'))
        r=QHBoxLayout();r.addWidget(label('Race date'));self.date=QLineEdit('');self.date.setPlaceholderText('YYYY-MM-DD');r.addWidget(self.date);r.addWidget(label('Forecast stage'));self.stage=QComboBox();self.stage.addItems(['grid','roster']);r.addWidget(self.stage);l.addLayout(r)
        self.stage.setToolTip('Grid uses known numbered slots; Pit lane receives no numbered-grid adjustment. Roster ignores all grid assignments.')
        self.entries=table(['Driver ID','Constructor ID','Grid / Pit lane / Unknown']);self.entries.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked|QAbstractItemView.EditTrigger.EditKeyPressed|QAbstractItemView.EditTrigger.AnyKeyPressed);self.entries.setSortingEnabled(False);self.entries.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.entries.setRowCount(3);self.entries.setMinimumHeight(130);l.addWidget(self.entries,1)
        r=QHBoxLayout();r.addWidget(button('Add entrant',self.add));r.addWidget(button('Remove selected',self.remove));r.addWidget(button('Load request JSON',self.load));r.addWidget(button('Run forecast',lambda:w.start_task('forecast')));r.addWidget(button('Export report',lambda:w.export_report('forecast')));l.addLayout(r)
        self.report_tabs=QTabWidget();l.addWidget(self.report_tabs,2)
        summary=QWidget();summary_layout=QVBoxLayout(summary);summary_layout.setContentsMargins(0,0,0,0)
        self.results=table(['Driver','Constructor','Win %','Podium %','Expected rank','Retirement indicator %']);summary_layout.addWidget(self.results,2)
        for column,width in enumerate((180,140,85,85,110,190)):self.results.setColumnWidth(column,width)
        self.results.sortItems(4,Qt.SortOrder.AscendingOrder)
        self.report_tabs.addTab(summary,'Summary')
        distribution=QWidget();distribution_layout=QVBoxLayout(distribution)
        distribution_layout.addWidget(label('Position probability (%) · Brighter cells indicate higher probability. Hover a cell for its precise value.'))
        self.distribution=PositionDistribution();distribution_layout.addWidget(self.distribution)
        distribution_layout.addWidget(label('Rows and columns each sum to 100% before rounding. Positions follow source classification order, including nonfinishers.'))
        self.report_tabs.addTab(distribution,'Position probabilities')
        chart_page=QWidget();chart_layout=QVBoxLayout(chart_page)
        try:
            import pyqtgraph as pg
            self.chart=pg.PlotWidget();self.chart.setBackground('#10151E');self.chart.setLabel('left','Win probability',units='%');self.chart.setYRange(0,100);self.chart.setMinimumHeight(150);chart_layout.addWidget(self.chart,1)
        except ImportError:self.chart=None;chart_layout.addWidget(label('PyQtGraph unavailable; table remains usable.'))
        self.chart_key=label('No forecast available.');chart_layout.addWidget(self.chart_key)
        self.report_tabs.addTab(chart_page,'Win probabilities')
        self.report_details=text_area();self.report_tabs.addTab(self.report_details,'Source and limitations')
        self.details=label('No forecast available.');l.addWidget(self.details)
        self.date.textChanged.connect(w.mark_dirty);self.stage.currentTextChanged.connect(w.mark_dirty);self.entries.itemChanged.connect(w.mark_dirty)
    def add(self):self.entries.insertRow(self.entries.rowCount());self.window.mark_dirty()
    def remove(self):
        for r in sorted({i.row() for i in self.entries.selectedIndexes()},reverse=True):self.entries.removeRow(r)
        self.window.mark_dirty()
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
        obj={'date':self.date.text().strip(),'stage':self.stage.currentText(),'entries':rows}
        return validate_request(obj) if strict else obj
    def set_request(self,obj):
        self.date.setText(str(obj.get('date','')));self.stage.setCurrentText(obj.get('stage','grid'));rows=obj.get('entries',[]);self.entries.setRowCount(max(3,len(rows)))
        for i in range(self.entries.rowCount()):
            e=rows[i] if i<len(rows) else {};g=e.get('grid');
            grid_text='Pit lane' if e.get('grid_status')=='pit_lane' else ('Unknown' if e and g is None else ('' if g is None else str(g)))
            for j,v in enumerate([e.get('driver',''),e.get('team',''),grid_text]):self.entries.setItem(i,j,QTableWidgetItem(str(v)))
    def load(self):
        p=QFileDialog.getOpenFileName(self,'Open request','','JSON (*.json)')[0]
        if p:
            try:self.set_request(validate_request(read_json(p)))
            except Exception as e:QMessageBox.warning(self,'Request',str(e))
    def show_report(self,obj):
        rows=obj['results'];fill(self.results,[[r['driver'],r['team'],round(100*r['win'],3),round(100*r['podium'],3),round(r['expected_position'],3),round(100*r['separate_retirement_indicator_probability'],3)] for r in rows])
        self.distribution.show_results(rows)
        request=obj.get('request',{});source=obj.get('source',{})
        self.details.setText(f"Forecast {request.get('date','unspecified')} · {obj.get('stage',request.get('stage','unspecified'))} stage · trained through {obj.get('training_through')} · {obj.get('samples')} samples. Uncalibrated probabilities.")
        notes=[self.details.text(),source.get('attribution',''),obj.get('validation_scope',''),obj.get('retirement_note',''),*obj.get('limitations',[])]
        self.report_details.setPlainText('\n\n'.join(str(note) for note in notes if note)+'\n\nSource provenance\n'+json.dumps(source,indent=2))
        if self.chart is not None:
            import pyqtgraph as pg
            abbreviations=[r['driver'].split('-')[-1][:3].upper() for r in rows]
            names=[name if abbreviations.count(name)==1 else f'{name}{i+1}' for i,name in enumerate(abbreviations)]
            self.chart.clear();self.chart.addItem(pg.BarGraphItem(x=list(range(len(rows))),height=[100*r['win'] for r in rows],width=.7,brush=self.window.settings['accent']));self.chart.getAxis('bottom').setTicks([list(enumerate(names))])
            self.chart_key.setText('Driver IDs abbreviated; bars follow expected-rank order. Hover this key for full IDs.')
            self.chart_key.setToolTip('\n'.join(f"{name}: {row['driver']}" for name,row in zip(names,rows)))
    def clear_report(self,message='No forecast available.'):
        self.results.setRowCount(0);self.distribution.clear_report();self.report_details.clear();self.details.setText(message);self.chart_key.setText(message);self.chart_key.setToolTip('')
        if self.chart is not None:
            self.chart.clear();self.chart.getAxis('bottom').setTicks([])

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
    def __init__(self,w,mode):
        super().__init__()
        self.window=w;self.mode=mode;self.data=None
        l=QVBoxLayout(self);l.addWidget(label(mode,'heading'))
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
        if mode=='Historical Explorer':l.addWidget(button('Use selected historical starting grid as retrospective request',self.use_grid))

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
        if self.mode=='Historical Explorer':self.event_details.set_metadata(d.get('event_metadata'))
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
        try:request=validate_request({'date':r[3],'stage':stage,'entries':grid})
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
