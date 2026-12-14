import os,json,sys,uuid,base64,time,shutil
from pathlib import Path
from PySide6.QtCore import Qt,QProcess,QTimer,QByteArray,QPropertyAnimation
from PySide6.QtGui import QAction,QKeySequence,QIcon
from PySide6.QtWidgets import (QMainWindow,QWidget,QTabWidget,QDockWidget,QListWidget,QListWidgetItem,QPlainTextEdit,QMessageBox,QFileDialog,QApplication,QSystemTrayIcon,QMenu,QStyle,QLabel,QGraphicsOpacityEffect,QVBoxLayout)
from app.core.state import PAGES,ROOT,read_json,atomic_json,project_payload,validate_project,validate_request,add_recent
from app.services.engine import Engine,parse_report
from app.services.report_store import snapshot_reports,restore_reports
from app.services.windows import set_startup
from app.components.widgets import label,button
from app.workspaces.pages import Overview,Predictions,Historical,Laboratory,Registry,Future
from app.workspaces.settings import SettingsPage
from app.workspaces.replay_lab import ReplayLab
from app.themes.style import apply_style

class MainWindow(QMainWindow):
    def __init__(self,settings,state_dir,initial_project=None):
        super().__init__();self.settings=settings;self.state_dir=Path(state_dir);self.engine=Engine(settings);self.dirty=False;self.discarding_changes=False;self.session_unsaved_reports=False;self.loading=True;self.project=None;self.recent=[];self.reports={};self.report_restore_errors=[];self.process=None;self.job=None;self.cancelled=False;self.closing=False;self.animation=None
        self.setWindowTitle('F1 Intelligence');self.resize(1450,900);self.setMinimumSize(880,570);self.setDockNestingEnabled(True)
        self.tabs=QTabWidget();self.tabs.setTabsClosable(True);self.tabs.setMovable(True);self.tabs.tabCloseRequested.connect(self.close_tab);self.tabs.currentChanged.connect(self.tab_changed);self.setCentralWidget(self.tabs)
        self.navigation=QListWidget()
        self.navigation_items={}
        groups={
            'Forecast and research':('Command Centre','Historical Explorer','Prediction Centre','Replay Lab','Mathematical Laboratory'),
            'Reference':('Driver Intelligence','Constructor Intelligence','Circuit Intelligence','Data Registry'),
            'Planned workspaces':('Telemetry Workstation','Race Strategy Simulator','Environmental Analysis'),
            'Preferences':('System Configuration',),
        }
        for group,names in groups.items():
            heading=QListWidgetItem(group,self.navigation)
            heading.setFlags(Qt.ItemFlag.ItemIsEnabled)
            font=heading.font()
            font.setBold(True)
            heading.setFont(font)
            for name in names:
                self.navigation_items[name]=QListWidgetItem(name,self.navigation)
        self.navigation.itemActivated.connect(lambda i:self.open_page(i.text()))
        self.navigation.itemClicked.connect(lambda i:self.open_page(i.text()))
        self.dock('Workspace navigation',self.navigation,Qt.DockWidgetArea.LeftDockWidgetArea,'navigation')
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.document().setMaximumBlockCount(1000);self.log_dock=self.dock('Activity and task log',self.log,Qt.DockWidgetArea.BottomDockWidgetArea,'activity')
        task=QWidget();tl=QVBoxLayout(task);self.task_label=label('Idle');tl.addWidget(self.task_label);tl.addWidget(button('Cancel running task',self.cancel_task));tl.addStretch();self.task_dock=self.dock('Task manager',task,Qt.DockWidgetArea.RightDockWidgetArea,'tasks')
        self.active_task=label('')
        self.active_task_cancel=button('Cancel',self.cancel_task)
        self.statusBar().addPermanentWidget(self.active_task)
        self.statusBar().addPermanentWidget(self.active_task_cancel)
        self.active_task.hide()
        self.active_task_cancel.hide()
        self.overview=Overview(self);self.predictions=Predictions(self);self.lab=Laboratory(self);self.registry=Registry(self);self.settings_page=SettingsPage(self)
        self.pages={'Command Centre':self.overview,'Prediction Centre':self.predictions,'Mathematical Laboratory':self.lab,'Data Registry':self.registry,'System Configuration':self.settings_page}
        for p in ('Driver Intelligence','Constructor Intelligence','Circuit Intelligence','Historical Explorer'):self.pages[p]=Historical(self,p)
        self.replay_lab=ReplayLab(self)
        self.pages['Replay Lab']=self.replay_lab
        self.pages['Historical Explorer'].history_loaded.connect(self.predictions.comparison.set_history)
        self.pages['Telemetry Workstation']=Future('Telemetry Workstation','Prepared workspace for synchronized speed, throttle, braking, gear and lap comparisons.',['Session-level telemetry adapter','Distance alignment and channel metadata','Verified sample rates and permissions'])
        self.pages['Race Strategy Simulator']=Future('Race Strategy Simulator','Prepared workspace for tyre stints, pit windows and scenario comparison.',['Tyre degradation model','Physical lap and race simulation','Safety-car and strategy validation'])
        self.pages['Environmental Analysis']=Future('Environmental Analysis','Prepared workspace for measured weather, reanalysis and forecast comparisons.',['Timestamped weather adapter','Source-type distinctions and historical availability','Validated environmental prediction features'])
        self.home = None
        self.ask_panel = None
        if os.getenv('F1_ASK_ENABLED') == '1':
            from app.components.ask import AskPanel
            self.ask_panel = AskPanel(self)
            self.ask_panel.hide()
        self.make_menus();self.tray=QSystemTrayIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon),self);self.tray.setToolTip('F1 Intelligence');menu=QMenu(self);menu.addAction('Restore',self.restore_window);menu.addAction('Exit',self.exit_app);self.tray.setContextMenu(menu);self.tray.activated.connect(lambda reason:self.restore_window() if reason==QSystemTrayIcon.ActivationReason.DoubleClick else None)
        self.autosave=QTimer(self);self.autosave.timeout.connect(self.save_recovery);self.clock=QTimer(self);self.clock.timeout.connect(self.update_task);self.clock.start(1000);self.apply_settings(settings,initial=True)
        action = self.toolbar.addAction('Ask F1', self.show_home)
        action.setShortcut('Ctrl+Shift+A')
        self.addAction(action)
        self.reset_docks()
        self.load_session(initial_project);self.loading=False;self.dirty=False
        if self.session_unsaved_reports:self.mark_dirty()
        self.statusBar().showMessage(self.restoration_status('Ready · offline'))
    def show_home(self):
        from app.components.home import Home
        from PySide6.QtWidgets import QStackedWidget
        if self.home is None:
            self.stack = QStackedWidget()
            self.stack.addWidget(self.takeCentralWidget())
            self.setCentralWidget(self.stack)
            self.home = Home(self)
            self.stack.addWidget(self.home)

        if self.stack.currentWidget() is self.home:
            return
        self.home.restore_comparison()
        self.advanced_layout = self.saveState(1)
        for dock in self.findChildren(QDockWidget):
            dock.hide()
        self.menuBar().hide()
        self.toolbar.hide()
        self.statusBar().hide()
        self.stack.setCurrentWidget(self.home)
        self.home.question.setFocus()

    def show_advanced(self):
        self.stack.setCurrentWidget(self.tabs)
        self.menuBar().show()
        self.statusBar().show()
        self.restoreState(self.advanced_layout, 1)
        self.toolbar.show()
        self.tabs.setFocus()

    def dock(self,title,widget,area,name):
        d=QDockWidget(title,self);d.setObjectName(name);d.setWidget(widget);d.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas);self.addDockWidget(area,d);return d
    def act(self,menu,title,fn,key=None,icon=None):
        a=QAction(title,self);a.triggered.connect(lambda checked=False:fn());
        if key:a.setShortcut(QKeySequence(key))
        if icon:a.setIcon(self.style().standardIcon(icon));a.setProperty('native_icon',icon.value)
        menu.addAction(a);return a
    def make_menus(self):
        mb=self.menuBar();file=mb.addMenu('&File');new=self.act(file,'New project',self.new_project,'Ctrl+N',QStyle.StandardPixmap.SP_FileIcon);op=self.act(file,'Open project…',self.open_dialog,'Ctrl+O',QStyle.StandardPixmap.SP_DialogOpenButton);save=self.act(file,'Save project',self.save_project,'Ctrl+S',QStyle.StandardPixmap.SP_DialogSaveButton);self.act(file,'Save as…',lambda:self.save_project(True),'Ctrl+Shift+S');self.recent_menu=file.addMenu('Recent projects');self.act(file,'Recover autosave…',self.recover);self.act(file,'Exit',self.exit_app,'Ctrl+Q')
        edit=mb.addMenu('&Edit');self.act(edit,'Preferences',lambda:self.open_page('System Configuration'),'Ctrl+,');view=mb.addMenu('&View');self.act(view,'Fullscreen',lambda:self.showNormal() if self.isFullScreen() else self.showFullScreen(),'F11');self.act(view,'Restore default docking',self.reset_docks);self.act(view,'Float activity panel',lambda:self.log_dock.setFloating(not self.log_dock.isFloating()));
        for d in self.findChildren(QDockWidget):view.addAction(d.toggleViewAction())
        analysis=mb.addMenu('&Analysis');
        for p in PAGES[2:9]:self.act(analysis,p,lambda n=p:self.open_page(n))
        self.act(analysis,'Replay Lab',lambda:self.open_page('Replay Lab'))
        pred=mb.addMenu('&Prediction');run=self.act(pred,'Run forecast',lambda:self.start_task('forecast'),'Ctrl+R',QStyle.StandardPixmap.SP_MediaPlay);self.act(pred,'Export forecast',lambda:self.export_report('forecast'));tools=mb.addMenu('&Tools');inspect=self.act(tools,'Inspect database',lambda:self.start_task('inspect'),None,QStyle.StandardPixmap.SP_BrowserReload);self.act(tools,'Run backtest',lambda:self.start_task('backtest'));self.act(tools,'Cancel active task',self.cancel_task);self.act(tools,'Data Registry',lambda:self.open_page('Data Registry'));window=mb.addMenu('&Window');self.act(window,'Next tab',lambda:self.tabs.setCurrentIndex((self.tabs.currentIndex()+1)%max(1,self.tabs.count())),'Ctrl+Tab');self.act(window,'Close current tab',lambda:self.close_tab(self.tabs.currentIndex()),'Ctrl+W');self.act(window,'Restore window',self.restore_window);help=mb.addMenu('&Help');self.act(help,'About',lambda:QMessageBox.information(self,'F1 Intelligence','Frontend v0.1.0 · Standalone engine adapter\nResearch prototype; not a calibrated prediction product.\nHistorical source: F1DB, CC BY 4.0.'))
        self.toolbar=self.addToolBar('Main toolbar');self.toolbar.setObjectName('main-toolbar');self.toolbar.addActions([new,op,save,inspect,run]);self.toolbar.addAction('Settings',lambda:self.open_page('System Configuration'))
    def reset_docks(self):
        navigation=self.findChild(QDockWidget,'navigation')
        for dock,area in [(navigation,Qt.DockWidgetArea.LeftDockWidgetArea),(self.log_dock,Qt.DockWidgetArea.BottomDockWidgetArea),(self.task_dock,Qt.DockWidgetArea.RightDockWidgetArea)]:
            dock.setFloating(False)
            self.addDockWidget(area,dock)
            dock.setVisible(dock is navigation)
        self.resizeDocks([navigation],[210],Qt.Orientation.Horizontal)
    def open_page(self,name):
        if name not in self.pages:return
        p=self.pages[name];i=self.tabs.indexOf(p)
        if i<0:i=self.tabs.addTab(p,name)
        self.tabs.setCurrentIndex(i)
        if name=='Replay Lab':p.activate()
    def close_tab(self,i):
        if 0<=i<self.tabs.count():
            p=self.tabs.widget(i);self.tabs.removeTab(i);p.hide();p.setParent(self)
    def tab_changed(self,i):
        if i<0:return
        name=self.tabs.tabText(i);self.navigation.setCurrentItem(self.navigation_items[name])
        if self.settings['animations'] and not self.loading:
            if self.animation is not None:self.animation.stop()
            p=self.tabs.widget(i);effect=QGraphicsOpacityEffect(p);p.setGraphicsEffect(effect);a=QPropertyAnimation(effect,b'opacity',self);a.setDuration(150);a.setStartValue(.65);a.setEndValue(1.);a.start();self.animation=a
    def mark_dirty(self,*_):
        if not self.loading:self.dirty=True;self.discarding_changes=False;self.setWindowTitle('F1 Intelligence *')
    def ask_discard(self):
        self.discarding_changes=False
        if not self.dirty or not self.settings['unsaved_warning']:return True
        r=QMessageBox.question(self,'Unsaved changes','Save changes before continuing?',QMessageBox.StandardButton.Save|QMessageBox.StandardButton.Discard|QMessageBox.StandardButton.Cancel)
        self.discarding_changes=r==QMessageBox.StandardButton.Discard
        return self.save_project() if r==QMessageBox.StandardButton.Save else r==QMessageBox.StandardButton.Discard
    def current_payload(self):
        tabs=[self.tabs.tabText(i) for i in range(self.tabs.count())];active=self.tabs.tabText(self.tabs.currentIndex()) if tabs else 'Command Centre';return project_payload(self.predictions.request(False),active,tabs,snapshot_reports(self.reports))
    def clear_reports(self):
        self.reports.clear()
        self.report_restore_errors=[]
        self.predictions.clear_report('No forecast loaded for this project.')
        self.overview.forecast.setText('No forecast loaded for this project.')
        self.lab.results.setRowCount(0)
        self.lab.note.setText('No backtest loaded.')
        self.overview.validation.setText('No backtest loaded.')
    def display_report(self,kind,obj,path,activate=False):
        if kind=='forecast':
            self.predictions.show_report(obj)
            self.overview.forecast.setText(f"{len(obj['results'])} entrants · training through {obj['training_through']}")
            name='Prediction Centre'
        else:
            self.lab.show_report(obj)
            if not activate:
                start,end=obj.get('from_year'),obj.get('to_year')
                if type(start) is int and type(end) is int and 2015<=start<=end<=2100:
                    self.lab.start.setValue(start);self.lab.end.setValue(end)
                if obj.get('stage') in ('grid','roster'):self.lab.stage.setCurrentText(obj['stage'])
            self.overview.validation.setText(f"{obj['evaluated']} races backtested")
            name='Mathematical Laboratory'
        self.reports[kind]=path
        if activate:self.open_page(name)
    def restore_saved_reports(self,payload,keep_valid_fallback=False):
        previous=dict(self.reports)
        paths,errors=restore_reports(payload,self.state_dir)
        if keep_valid_fallback and errors:
            # A damaged session must not erase intact reports in its saved project.
            for kind,path in previous.items():
                if kind not in paths:paths[kind]=path
        self.clear_reports()
        for kind,path in paths.items():
            try:
                self.display_report(kind,read_json(path),path)
                self.log.appendPlainText(f'Restored saved {kind} report')
            except Exception as e:errors.append(f'{kind}: {e}')
        self.report_restore_errors=errors
        for error in errors:self.log.appendPlainText('Saved report could not be restored: '+error)
    def restoration_status(self,prefix):
        if self.report_restore_errors:return prefix+' · Some saved reports could not be restored; see Activity log.'
        if self.reports:return prefix+' · Restored '+', '.join(self.reports)
        return prefix+' · No completed reports loaded'
    def apply_project(self,obj):
        if self.process is not None:raise ValueError('Cancel or finish the active task before changing projects.')
        obj=validate_project(obj);was_loading=self.loading;self.loading=True
        try:
            self.predictions.set_request(obj['request']);self.restore_saved_reports(obj.get('reports',{}))
            while self.tabs.count():self.close_tab(0)
            for p in obj['tabs']:self.open_page(p)
            if obj['tabs']:self.open_page(obj['active'])
        finally:self.loading=was_loading;self.dirty=False;self.discarding_changes=False;self.session_unsaved_reports=False;self.setWindowTitle('F1 Intelligence')
    def new_project(self):
        if self.process is not None:return self.statusBar().showMessage('Cancel or finish active task first.')
        if self.ask_discard():self.project=None;self.apply_project(project_payload({'date':'','stage':'grid','entries':[]},'Command Centre',['Command Centre']))
    def open_dialog(self):
        if self.process is not None:return self.statusBar().showMessage('Cancel or finish active task first.')
        p=QFileDialog.getOpenFileName(self,'Open project',self.settings['project_location'],'F1 project (*.f1project *.json)')[0]
        if p:self.open_project(p)
    def open_project(self,p,ask=True):
        if self.process is not None:return self.statusBar().showMessage('Cancel or finish active task first.')
        if ask and not self.ask_discard():return
        try:self.apply_project(read_json(p));self.project=Path(p);self.remember(p);self.statusBar().showMessage(self.restoration_status('Opened '+str(p)))
        except Exception as e:QMessageBox.warning(self,'Open project',str(e))
    def save_project(self,save_as=False):
        p=self.project
        if p is None or save_as:
            ext='.json' if self.settings['default_format']=='JSON' else '.f1project';name=QFileDialog.getSaveFileName(self,'Save project',str(Path(self.settings['project_location'])/('untitled'+ext)),'F1 project (*.f1project);;JSON (*.json)')[0]
            if not name:return False
            p=Path(name);p=p if p.suffix else p.with_suffix(ext)
        try:atomic_json(p,self.current_payload());self.project=p;self.remember(p);self.dirty=False;self.session_unsaved_reports=False;self.setWindowTitle('F1 Intelligence');self.statusBar().showMessage('Saved '+str(p));return True
        except Exception as e:QMessageBox.warning(self,'Save project',str(e));return False
    def remember(self,p):self.recent=add_recent(self.recent,p,self.settings['recent_limit']);self.refresh_recent()
    def refresh_recent(self):
        self.recent_menu.clear()
        for p in self.recent:self.recent_menu.addAction(p,lambda checked=False,path=p:self.open_project(path))
        self.recent_menu.addSeparator();self.recent_menu.addAction('Clear history',self.clear_recent)
    def clear_recent(self):self.recent=[];self.refresh_recent();self.save_session()
    def save_recovery(self):
        if self.dirty and self.settings['autosave']:
            try:atomic_json(self.state_dir/'recovery.json',self.current_payload());self.statusBar().showMessage('Recovery snapshot saved (original project unchanged)')
            except Exception as e:self.log.appendPlainText('Autosave failed: '+str(e))
    def recover(self):
        if self.process is not None:return self.statusBar().showMessage('Cancel or finish active task first.')
        p=self.state_dir/'recovery.json'
        if p.exists() and self.ask_discard():
            try:self.apply_project(read_json(p));self.project=None;self.mark_dirty()
            except Exception as e:QMessageBox.warning(self,'Recovery',str(e))
    def save_session(self):
        try:
            session={'geometry':bytes(self.saveGeometry().toBase64()).decode(),'layout':bytes((self.advanced_layout if self.home and self.stack.currentWidget() is self.home else self.saveState(1)).toBase64()).decode(),'project':str(self.project) if self.project else None,'tabs':[self.tabs.tabText(i) for i in range(self.tabs.count())],'active':self.tabs.tabText(self.tabs.currentIndex()),'recent':self.recent}
            if not self.discarding_changes:session['reports']=snapshot_reports(self.reports)
            atomic_json(self.state_dir/'session.json',session)
        except Exception as e:self.log.appendPlainText('Session save failed: '+str(e))
    def load_session(self,initial):
        try:d=read_json(self.state_dir/'session.json')
        except Exception:d={}
        if not isinstance(d,dict):d={}
        recent=d.get('recent',[])
        self.recent=[p for p in recent if isinstance(p,str)][:self.settings['recent_limit']] if isinstance(recent,list) else [];self.refresh_recent()
        if self.settings['restore_session']:
            try:
                if d.get('geometry'):self.restoreGeometry(QByteArray.fromBase64(d['geometry'].encode()))
                if d.get('layout'):self.restoreState(QByteArray.fromBase64(d['layout'].encode()),1)
            except Exception:pass
        mode=self.settings['startup_behavior']
        if initial:self.open_project(initial,False)
        elif mode=='Previous session' and self.settings['restore_session']:
            project=d.get('project')
            if isinstance(project,str) and project and Path(project).is_file():self.open_project(project,False)
            if 'reports' in d:
                project_reports=snapshot_reports(self.reports)
                self.restore_saved_reports(d['reports'],keep_valid_fallback=True)
                self.session_unsaved_reports=snapshot_reports(self.reports)!=project_reports
                # For an unnamed/missing project, recover only a verified forecast
                # request, never arbitrary draft data from report metadata.
                if self.project is None and 'forecast' in self.reports:
                    try:self.predictions.set_request(validate_request(read_json(self.reports['forecast']).get('request')),show_editor=False)
                    except (ValueError,TypeError,KeyError) as e:self.log.appendPlainText('Saved forecast request not restored: '+str(e))
            tabs=d.get('tabs')
            if isinstance(tabs,list):
                while self.tabs.count():self.close_tab(0)
                for p in tabs:
                    if isinstance(p,str):self.open_page(p)
                active=d.get('active')
                if isinstance(active,str) and active in tabs:self.open_page(active)
        elif mode!='Blank workspace':self.open_page('Command Centre')
    def apply_settings(self,s,initial=False):
        if not initial:
            engine_keys=('data_root','engine_root','engine_python','source_version','samples','seed')
            if self.process is not None and any(s[k]!=self.settings[k] for k in engine_keys):
                raise ValueError('Cancel or finish the active task before changing engine or data settings.')
            if s['startup_windows']!=self.settings['startup_windows']:set_startup(s['startup_windows'])
            atomic_json(self.state_dir/'settings.json',s)
        self.settings=s;self.engine=Engine(s);apply_style(QApplication.instance(),self,s);self.toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly if s['icon_style']=='Text only' else Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        if not initial:
            form = self.pages['Driver Intelligence'].form
            if form.isVisible():
                form.reload()
        if s['tray'] and QSystemTrayIcon.isSystemTrayAvailable():self.tray.show()
        else:self.tray.hide()
        self.autosave.stop();
        if s['autosave']:self.autosave.start(s['autosave_interval']*60000)
        self.recent=self.recent[:s['recent_limit']];self.refresh_recent();self.statusBar().showMessage('Settings applied')
    def start_task(self,kind):
        if self.process is not None:self.statusBar().showMessage('Another engine task is running.');return
        try:
            if kind=='forecast':
                request=self.predictions.request()
                if self.settings['confirmations'] and QMessageBox.question(self,'Run forecast','Confirm the entrant roster and cutoff are appropriate for the intended forecast?')!=QMessageBox.StandardButton.Yes:return
            run=self.state_dir/'runs'/uuid.uuid4().hex;run.mkdir(parents=True);out=run/'report.json';req=None;years=None;stage='grid'
            if kind=='forecast':
                req=run/'request.json';atomic_json(req,request)
            if kind=='backtest':years=(self.lab.start.value(),self.lab.end.value());stage=self.lab.stage.currentText()
            exe,args,cwd=self.engine.command(kind,out,req,years,stage)
        except Exception as e:QMessageBox.warning(self,'Engine request',str(e));return
        p=QProcess(self);p.setProgram(exe);p.setArguments(args);p.setWorkingDirectory(cwd);self.process=p;self.job=(kind,out,run,time.monotonic());self.cancelled=False;self.stdout=bytearray();self.stderr=bytearray();p.readyReadStandardOutput.connect(lambda:self.read_output(p));p.readyReadStandardError.connect(lambda:self.read_output(p));p.finished.connect(lambda code,status:self.finish_task(code,status,p));p.errorOccurred.connect(lambda error:self.process_error(error,p));self.log.appendPlainText('Started '+kind);self.update_task();p.start()
    def read_output(self,process=None):
        if self.process is not None and (process is None or process is self.process):self.stdout.extend(bytes(self.process.readAllStandardOutput()));self.stderr.extend(bytes(self.process.readAllStandardError()))
    def process_error(self,error,process=None):
        if self.process is not None and (process is None or process is self.process) and error==QProcess.ProcessError.FailedToStart:self.log.appendPlainText(self.process.errorString());self.finish_task(-1,QProcess.ExitStatus.CrashExit,self.process)
    def update_task(self):
        busy=self.job is not None and self.process is not None
        if busy:
            kind,_,_,start=self.job;self.task_label.setText(f'{kind}\nElapsed {time.monotonic()-start:.1f} s\nPID {self.process.processId()}\nProgress not exposed by engine')
            name={'forecast':'Running forecast','history':'Loading history','inspect':'Inspecting database','backtest':'Running backtest'}[kind]
            self.active_task.setText(f'{name} · {time.monotonic()-start:.0f} s')
        else:self.task_label.setText('Idle')
        self.active_task.setVisible(busy)
        self.active_task_cancel.setVisible(busy)
        self.predictions.sync_run_button()
    def cancel_task(self):
        if self.process:self.cancelled=True;self.process.kill();self.log.appendPlainText('Cancellation requested')
    def finish_task(self,code,exit_status,process=None):
        if self.process is None or (process is not None and process is not self.process):return
        self.read_output();p=self.process;kind,out,run,_=self.job;self.process=None;self.job=None;p.deleteLater();self.update_task()
        if self.cancelled:self.log.appendPlainText('Task cancelled; partial results ignored.');self.statusBar().showMessage(f'{kind} cancelled');return
        if code!=0 or exit_status!=QProcess.ExitStatus.NormalExit:self.log.appendPlainText(self.stderr.decode('utf-8','replace')[-10000:]);self.statusBar().showMessage(f'{kind} failed');QMessageBox.warning(self,'Engine task failed',f'{kind} exited with code {code}. See activity log.');return
        try:
            obj=parse_report(read_json(out) if kind in ('forecast','backtest') else json.loads(self.stdout.decode('utf-8')),kind)
            if kind=='inspect':self.overview.status.setText(f"Verified source: {obj['races']} races · {obj['usable']} usable · latest {obj['latest']}\n{obj['source']['attribution']}")
            elif kind=='history':
                for v in self.pages.values():
                    if isinstance(v,Historical):v.set_data(obj)
            elif kind in ('forecast','backtest'):self.display_report(kind,obj,out,activate=True);self.mark_dirty()
            self.log.appendPlainText(f'Completed {kind}');self.statusBar().showMessage(f'{kind} completed')
        except Exception as e:self.log.appendPlainText('Invalid result: '+str(e));QMessageBox.warning(self,'Engine report',str(e))
    def export_report(self,kind):
        p=self.reports.get(kind)
        if not p:return self.statusBar().showMessage('No completed report to export.')
        dest=QFileDialog.getSaveFileName(self,'Export report',str(Path(self.settings['project_location'])/(kind+'.json')),'JSON (*.json)')[0]
        if dest:
            try:atomic_json(dest,read_json(p))
            except Exception as e:QMessageBox.warning(self,'Export',str(e))
    def restore_window(self):self.showNormal();self.raise_();self.activateWindow()
    def exit_app(self):self.closing=True;self.close()
    def closeEvent(self,e):
        if not self.closing and self.settings['close_behavior']=='Minimize':
            if self.settings['tray'] and self.tray.isVisible():self.hide()
            else:self.showMinimized()
            e.ignore();return
        if self.process is not None:QMessageBox.information(self,'Task running','Finish or cancel the active task before exiting.');self.closing=False;e.ignore();return
        if not self.ask_discard():self.closing=False;e.ignore();return
        if self.ask_panel: self.ask_panel.stop()
        self.save_recovery();self.save_session();self.tray.hide();e.accept();QApplication.instance().quit()
    def changeEvent(self,e):
        super().changeEvent(e)
        if self.isMinimized() and hasattr(self,'tray') and self.settings['tray'] and self.tray.isVisible():QTimer.singleShot(0,self.hide)
