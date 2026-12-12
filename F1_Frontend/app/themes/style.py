from PySide6.QtGui import QColor,QFont,QPalette
from PySide6.QtCore import QSize

DARK=dict(background='#10151E',panel='#192330',text='#E5ECF4',border='#344152')
LIGHT=dict(background='#F1F4F8',panel='#FFFFFF',text='#192330',border='#C4CCD7')

def apply_style(app,window,s):
    theme=s['theme']; p=app.style().standardPalette()
    if theme=='System':
        colors={'background':p.color(QPalette.ColorRole.Window).name(),'panel':p.color(QPalette.ColorRole.Base).name(),'text':p.color(QPalette.ColorRole.WindowText).name(),'border':p.color(QPalette.ColorRole.Mid).name()}
    else:colors=DARK if theme=='Dark' else LIGHT if theme=='Light' else s['custom_palette']
    bg,panel,fg,border=[colors[k] for k in ('background','panel','text','border')];accent=s['accent'];pad={'Compact':5,'Comfortable':8,'Spacious':12}[s['density']]
    accent_color=QColor(accent)
    channels=[channel/12.92 if channel<=.04045 else ((channel+.055)/1.055)**2.4
              for channel in (accent_color.redF(),accent_color.greenF(),accent_color.blueF())]
    accent_luminance=sum(channel*weight for channel,weight in zip(channels,(.2126,.7152,.0722)))
    accent_text='#000000' if accent_luminance>.179 else '#FFFFFF'
    font=QFont(s['font_family']);font.setPointSizeF(s['font_size']*s['scale']/100);app.setFont(font)
    for role,c in [(QPalette.ColorRole.Window,bg),(QPalette.ColorRole.Base,panel),(QPalette.ColorRole.AlternateBase,bg),(QPalette.ColorRole.WindowText,fg),(QPalette.ColorRole.Text,fg),(QPalette.ColorRole.Button,panel),(QPalette.ColorRole.ButtonText,fg),(QPalette.ColorRole.Highlight,accent),(QPalette.ColorRole.HighlightedText,'#FFFFFF')]:p.setColor(role,QColor(c))
    app.setPalette(p)
    app.setStyleSheet(f'''
    QMainWindow,QWidget {{ color:{fg}; background:{bg}; }}
    QLineEdit,QPlainTextEdit,QTextEdit,QComboBox,QSpinBox,QDateEdit,QTableWidget,QTableView,QListWidget {{ background:{panel}; border:1px solid {border}; border-radius:3px; padding:{pad}px; selection-background-color:{accent}; }}
    QPushButton,QToolButton {{ background:{panel}; border:1px solid {border}; border-radius:3px; padding:{pad}px; }}
    QPushButton:hover,QToolButton:hover {{ border-color:{accent}; }}
    QPushButton[primary="true"]:enabled {{ background:{accent}; color:{accent_text}; font-weight:600; }}
    QPushButton[primary="true"]:hover,QPushButton[primary="true"]:focus {{ border-color:{fg}; }}
    QPushButton:disabled,QToolButton:disabled {{ color:#8993A2; }}
    QHeaderView::section,QDockWidget::title,QMenuBar,QMenu,QToolBar {{ background:{panel}; padding:{pad}px; border:0; }}
    QTabBar::tab {{ background:{panel}; padding:{pad+4}px; border:1px solid {border}; }}
    QTabBar::tab:selected {{ border-bottom:2px solid {accent}; }}
    QLabel[role="heading"] {{ font-size:{int(19*s['scale']/100)}pt; font-weight:600; }}
    QLabel[role="subheading"] {{ font-size:{int(12*s['scale']/100)}pt; font-weight:600; }}
    QLabel[role="muted"] {{ color:{fg}; }}
    QGroupBox {{ border:1px solid {border}; margin-top:12px; padding:8px; }}
    QGroupBox::title {{ subcontrol-origin:margin; left:8px; }}
    QSplitter::handle {{ background:{border}; }}
    QProgressBar {{ background:{panel}; border:1px solid {border}; border-radius:3px; min-height:10px; max-height:10px; }}
    QProgressBar::chunk {{ background:{accent}; }}
    ''')
    window.setWindowOpacity(s['opacity']/100 if s['transparency'] else 1.0)
    window.setIconSize(QSize(s['icon_size'],s['icon_size']))
    return colors
