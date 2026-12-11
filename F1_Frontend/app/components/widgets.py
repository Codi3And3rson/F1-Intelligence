from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,QPushButton,QPlainTextEdit

def label(text,role=None):
    w=QLabel(text);w.setTextFormat(Qt.TextFormat.PlainText);w.setWordWrap(True)
    if role:w.setProperty('role',role)
    return w

def page(title,description):
    w=QWidget();l=QVBoxLayout(w);l.setContentsMargins(18,16,18,16);l.setSpacing(10);l.addWidget(label(title,'heading'));l.addWidget(label(description,'muted'));return w,l

def table(headers):
    w=QTableWidget(0,len(headers));w.setHorizontalHeaderLabels(headers);w.setAlternatingRowColors(True);w.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);w.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);w.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive);w.horizontalHeader().setStretchLastSection(True);return w

def fill(w,rows):
    w.setSortingEnabled(False);w.setRowCount(len(rows))
    for i,row in enumerate(rows):
        for j,value in enumerate(row):
            item=QTableWidgetItem();item.setData(Qt.ItemDataRole.DisplayRole,value if isinstance(value,(int,float)) else str(value if value is not None else ''));w.setItem(i,j,item)
    w.setSortingEnabled(True)

def button(text,fn):
    w=QPushButton(text);w.clicked.connect(lambda checked=False:fn());return w

def text_area():
    w=QPlainTextEdit();w.setReadOnly(True);return w
