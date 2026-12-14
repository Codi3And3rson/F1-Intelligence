"""Windows desktop smoke test using MainWindow and the real local archive."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.core.state import normalize
from app.core.window import MainWindow

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data',required=True,type=Path)
    p.add_argument('--screenshots',required=True,type=Path)
    args=p.parse_args()
    args.screenshots.mkdir(parents=True,exist_ok=True)
    app=QApplication([sys.argv[0]])
    app.setApplicationName('F1 Intelligence Replay Lab QA')
    src=args.data/'F1_Prediction_Engine/outputs/stage-benchmark-2023-2026.json'
    initial=src.read_bytes()
    with TemporaryDirectory(prefix='f1-replay-lab-') as state:
        w=MainWindow(normalize(dict(data_root=str(args.data),restore_session=False,autosave=False)),Path(state))
        w.resize(1440,870)
        w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        w.show_home()
        w.show()
        QTest.qWait(150)
        QTest.mouseClick(w.home.advanced,Qt.MouseButton.LeftButton)
        item=w.navigation_items['Replay Lab']
        w.navigation.scrollToItem(item)
        QTest.mouseClick(w.navigation.viewport(),Qt.MouseButton.LeftButton,pos=w.navigation.visualItemRect(item).center())
        QTest.qWait(200)
        lab=w.replay_lab
        assert w.tabs.currentWidget() is lab and lab.isVisible()
        assert lab.forecasts.rowCount()==22 and 'Abu Dhabi' in lab.event.currentText()
        assert 'Actual result hidden' in lab.result_text.text() and lab.actual.rowCount()==0
        assert not lab.reveal.isEnabled()
        assert w.grab().save(str(args.screenshots/'01-Abu-Dhabi-Before-Reveal.png'))
        QTest.mouseClick(lab.lock,Qt.MouseButton.LeftButton)
        assert lab.actual.rowCount()==0 and lab.receipt.is_file()
        assert not {'winner','actual_rank'} & json.loads(lab.receipt.read_text()).keys()
        QTest.mouseClick(lab.reveal,Qt.MouseButton.LeftButton)
        assert lab.actual.isVisible() and lab.actual.rowCount()==22
        assert lab.actual.item(0,1).text()=='Max Verstappen'
        QTest.qWait(150)
        assert w.grab().save(str(args.screenshots/'02-Abu-Dhabi-Revealed.png'))
        QTest.mouseClick(lab.tabs.tabBar(),Qt.MouseButton.LeftButton,pos=lab.tabs.tabBar().tabRect(1).center())
        QTest.mouseClick(lab.season_score,Qt.MouseButton.LeftButton)
        assert lab.season_table.rowCount()==2 and '23 matched races' in lab.season_text.text()
        assert lab.rounds.rowCount()==23
        observed={lab.season_table.item(i,0).text():lab.season_table.item(i,2).text() for i in range(2)}
        assert observed=={'Existing engine':'9/23','Grid only':'15/23'}
        QTest.qWait(150)
        assert w.grab().save(str(args.screenshots/'03-2026-Season-Scorecard.png'))
        lab.stage.setCurrentIndex(lab.stage.findData('pre_grid'))
        assert not lab.actual.rowCount() and not lab.season_table.rowCount() and not lab.reveal.isEnabled()
        QTest.mouseClick(lab.season_score,Qt.MouseButton.LeftButton)
        observed={lab.season_table.item(i,0).text():lab.season_table.item(i,2).text() for i in range(2)}
        assert observed=={'Existing engine':'6/23','Recent form':'7/23'}
        assert src.read_bytes()==initial and not w.dirty and not w.reports and w.process is None
        w.close()
        app.processEvents()
    print('PASS: desktop Advanced Workspace, Abu Dhabi lock/reveal, season scorecard, pre-grid reset, sources unchanged.')
if __name__=='__main__':main()
