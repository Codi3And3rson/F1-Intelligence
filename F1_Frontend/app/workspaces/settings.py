import sys
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QFormLayout,QScrollArea,QGroupBox,QCheckBox,QComboBox,QSpinBox,QLineEdit,QFontComboBox,QColorDialog,QFileDialog,QMessageBox,QHBoxLayout)
from PySide6.QtGui import QColor,QFont
from app.core.state import DEFAULTS,ENUMS,BOUNDS,normalize,atomic_json,read_json,valid_color
from app.components.widgets import label,button
from app.services.windows import register_association

GROUPS=[('General',[('startup_windows','Launch at system startup'),('startup_behavior','Startup behaviour'),('restore_session','Restore previous session'),('tray','Minimize to system tray'),('close_behavior','Close button behaviour'),('single_instance','Single-instance mode (next launch)'),('project_location','Default project location'),('default_format','Default file format'),('recent_limit','Recent file history limit'),('confirmations','Confirmation dialogs'),('autosave','Autosave recovery snapshot'),('autosave_interval','Autosave interval (minutes)'),('unsaved_warning','Unsaved changes warning')]),('Appearance',[('theme','Theme'),('accent','Accent colour'),('scale','UI scaling (%) — font and spacing'),('font_family','Font family'),('font_size','Font size (pt)'),('density','Interface density'),('icon_size','Icon size'),('icon_style','Icon style'),('animations','Workspace fade animation'),('transparency','Window transparency'),('opacity','Opacity (%)'),('background_effects','Background effects (not implemented)'),('native_title_bar','Native title bar (custom not implemented)')]),('Engine and data',[('data_root','Data root'),('engine_root','Standalone engine directory'),('engine_python','Engine Python executable (optional)'),('source_version','F1DB version (blank = unique verified release)'),('samples','Simulation samples'),('seed','Simulation seed')])]
GROUPS.append(('Driver Intelligence', [('driver_form_path', '2026 Form JSON (optional)')]))
class SettingsPage(QWidget):
    def __init__(self,window):
        super().__init__();self.window=window;self.fields={};self.palette=dict(window.settings['custom_palette']);outer=QVBoxLayout(self);outer.addWidget(label('System Configuration','heading'));outer.addWidget(label('Preferences are local to this Windows user. Apply changes explicitly.'))
        scroll=QScrollArea();scroll.setWidgetResizable(True);body=QWidget();layout=QVBoxLayout(body);scroll.setWidget(body);outer.addWidget(scroll,1)
        for title,fields in GROUPS:
            group=QGroupBox(title);form=QFormLayout(group);layout.addWidget(group)
            for key,name in fields:
                value=window.settings[key]
                if key in ENUMS:w=QComboBox();w.addItems(ENUMS[key]);w.setCurrentText(value)
                elif type(value)==bool:w=QCheckBox();w.setChecked(value)
                elif key in BOUNDS:w=QSpinBox();w.setRange(*BOUNDS[key]);w.setValue(value)
                elif key=='font_family':w=QFontComboBox();w.setCurrentFont(QFont(value))
                else:w=QLineEdit(value)
                self.fields[key]=w
                if key in ('background_effects','native_title_bar') or (key=='startup_windows' and sys.platform!='win32'):w.setEnabled(False)
                if key in ('project_location','data_root','engine_root','engine_python','driver_form_path','accent'):
                    row=QWidget();r=QHBoxLayout(row);r.setContentsMargins(0,0,0,0);r.addWidget(w);r.addWidget(button('Choose…',lambda k=key:self.choose(k)));form.addRow(name,row)
                else:form.addRow(name,w)
        group=QGroupBox('Custom theme palette');form=QFormLayout(group);layout.addWidget(group);self.colors={}
        for key,value in self.palette.items():
            w=QLineEdit(value);self.colors[key]=w;form.addRow(key.title(),w)
        row=QHBoxLayout();row.addWidget(button('Import theme',self.import_theme));row.addWidget(button('Export theme',self.export_theme));form.addRow(row)
        group=QGroupBox('Windows file associations');g=QVBoxLayout(group);g.addWidget(label('Register .f1project with Open With; choose the default app in Windows Settings. JSON associations are not changed.'));b=button('Register project file type',self.associate);b.setEnabled(sys.platform=='win32');g.addWidget(b);layout.addWidget(group)
        layout.addStretch();outer.addWidget(button('Apply settings',self.apply));outer.addWidget(button('Reset form to defaults',lambda:self.load(DEFAULTS)))
    def choose(self,key):
        w=self.fields[key]
        if key=='accent':c=QColorDialog.getColor(QColor(w.text()),self);v=c.name() if c.isValid() else ''
        elif key=='driver_form_path':v=QFileDialog.getOpenFileName(self,'2026 Driver Form',w.text(),'JSON (*.json)')[0]
        elif key=='engine_python':v=QFileDialog.getOpenFileName(self,'Engine Python',w.text())[0]
        else:v=QFileDialog.getExistingDirectory(self,'Select folder',w.text())
        if v:w.setText(v)
    def values(self):
        d={}
        for k,w in self.fields.items():
            if isinstance(w,QCheckBox):d[k]=w.isChecked()
            elif isinstance(w,QFontComboBox):d[k]=w.currentFont().family()
            elif isinstance(w,QComboBox):d[k]=w.currentText()
            elif isinstance(w,QSpinBox):d[k]=w.value()
            else:d[k]=w.text()
        d['custom_palette']={k:w.text() for k,w in self.colors.items()}
        if not valid_color(d['accent']) or not all(valid_color(v) for v in d['custom_palette'].values()):raise ValueError('Colours must use #RRGGBB')
        return normalize(d)
    def load(self,d):
        for k,w in self.fields.items():
            v=d[k]
            if isinstance(w,QCheckBox):w.setChecked(v)
            elif isinstance(w,QFontComboBox):w.setCurrentFont(QFont(v))
            elif isinstance(w,QComboBox):w.setCurrentText(v)
            elif isinstance(w,QSpinBox):w.setValue(v)
            else:w.setText(v)
        for k,w in self.colors.items():w.setText(d['custom_palette'][k])
    def apply(self):
        try:self.window.apply_settings(self.values())
        except Exception as e:QMessageBox.warning(self,'Settings',str(e))
    def import_theme(self):
        path=QFileDialog.getOpenFileName(self,'Import theme','','Theme JSON (*.json)')[0]
        if path:
            try:
                d=read_json(path);p=d['custom_palette'];a=d['accent']
                if set(p)!=set(self.colors) or not all(valid_color(c) for c in [a,*p.values()]):raise ValueError('Invalid theme palette')
                for k,w in self.colors.items():w.setText(p[k])
                self.fields['accent'].setText(a);self.fields['theme'].setCurrentText('Custom')
            except Exception as e:QMessageBox.warning(self,'Theme import',str(e))
    def export_theme(self):
        path=QFileDialog.getSaveFileName(self,'Export theme','f1-theme.json','Theme JSON (*.json)')[0]
        if path:
            try:d=self.values();atomic_json(path,{'custom_palette':d['custom_palette'],'accent':d['accent']})
            except Exception as e:QMessageBox.warning(self,'Theme export',str(e))
    def associate(self):
        try:register_association();QMessageBox.information(self,'File associations','Registered Open With option. Select the default in Windows Settings.')
        except Exception as e:QMessageBox.warning(self,'File associations',str(e))
