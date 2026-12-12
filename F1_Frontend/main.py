from pathlib import Path
import sys,argparse
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtCore import QStandardPaths,QLockFile
from app.core.state import read_settings,normalize
from app.core.window import MainWindow

def main():
    p=argparse.ArgumentParser();p.add_argument('project',nargs='?');p.add_argument('--state-dir',type=Path);args=p.parse_args();app=QApplication([sys.argv[0]]);app.setOrganizationName('F1 Intelligence');app.setApplicationName('F1 Intelligence');app.setQuitOnLastWindowClosed(False)
    state=args.state_dir or Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation));state.mkdir(parents=True,exist_ok=True)
    try:s=read_settings(state/'settings.json')
    except Exception as e:QMessageBox.warning(None,'Settings recovery','Using defaults: '+str(e));s=normalize({})
    lock=QLockFile(str(state/'instance.lock'))
    if s['single_instance'] and not lock.tryLock(0):QMessageBox.information(None,'F1 Intelligence','An application instance is already using this profile.');return 1
    w=MainWindow(s,state,args.project)
    if not args.project:
        w.show_home()
    w.show()
    return app.exec()
if __name__=='__main__':raise SystemExit(main())
