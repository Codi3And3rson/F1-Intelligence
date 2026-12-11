"""Explicit opt-in current-user Windows registration. No elevation."""
import subprocess,sys
from pathlib import Path
APP='F1 Intelligence';PROG='F1Intelligence.Project'

def command(project=False):
    exe=Path(sys.executable); gui=exe.with_name('pythonw.exe')
    if gui.is_file():exe=gui
    main=Path(__file__).resolve().parents[2]/'main.py'
    cmd=subprocess.list2cmdline([str(exe),str(main)])
    return cmd+(' "%1"' if project else '')

def set_startup(enabled):
    if sys.platform!='win32':raise OSError('Windows only')
    import winreg as w
    with w.CreateKey(w.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Run') as key:
        if enabled:w.SetValueEx(key,APP,0,w.REG_SZ,command())
        else:
            try:w.DeleteValue(key,APP)
            except FileNotFoundError:pass

def register_association():
    if sys.platform!='win32':raise OSError('Windows only')
    import winreg as w
    base='Software\\Classes\\'
    with w.CreateKey(w.HKEY_CURRENT_USER,base+PROG) as key:w.SetValueEx(key,'',0,w.REG_SZ,'F1 Intelligence project')
    with w.CreateKey(w.HKEY_CURRENT_USER,base+PROG+r'\shell\open\command') as key:w.SetValueEx(key,'',0,w.REG_SZ,command(True))
    with w.CreateKey(w.HKEY_CURRENT_USER,base+r'.f1project\OpenWithProgids') as key:w.SetValueEx(key,PROG,0,w.REG_NONE,b'')
    # Does not override Windows UserChoice or claim all JSON files.
