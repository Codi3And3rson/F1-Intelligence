"""Portable settings and project state; no Qt dependency."""
import json, os, tempfile, copy
from pathlib import Path
from datetime import date
import re

PAGES = ('Command Centre','Prediction Centre','Driver Intelligence','Constructor Intelligence','Circuit Intelligence','Telemetry Workstation','Race Strategy Simulator','Environmental Analysis','Historical Explorer','Mathematical Laboratory','Data Registry','System Configuration','Replay Lab')
ROOT = Path(__file__).resolve().parents[2]
DEFAULTS = dict(startup_windows=False,startup_behavior='Home',restore_session=True,tray=False,close_behavior='Exit',single_instance=True,project_location=str(ROOT.parent),default_format='F1 project',recent_limit=10,confirmations=True,autosave=True,autosave_interval=5,unsaved_warning=True,theme='Dark',accent='#F05258',scale=100,font_family='Segoe UI',font_size=10,density='Compact',icon_size=20,icon_style='Native',animations=False,transparency=False,opacity=95,background_effects='None',native_title_bar=True,custom_palette={'background':'#10151E','panel':'#192330','text':'#E5ECF4','border':'#344152'},data_root=str(ROOT.parent),engine_root=str(ROOT.parent/'F1_Prediction_Engine'),engine_python='',driver_form_path='',source_version='',samples=8192,seed=42)
ENUMS={'startup_behavior':('Home','Blank workspace','Previous session'),'close_behavior':('Exit','Minimize'),'default_format':('F1 project','JSON'),'theme':('Dark','Light','System','Custom'),'density':('Compact','Comfortable','Spacious'),'icon_style':('Native','Text only'),'background_effects':('None',)}
BOUNDS={'recent_limit':(0,100),'autosave_interval':(1,120),'scale':(75,200),'font_size':(8,24),'icon_size':(16,48),'opacity':(50,100),'samples':(100,1000000),'seed':(0,2147483647)}

def valid_color(v):return isinstance(v,str) and bool(re.fullmatch(r'#[0-9a-fA-F]{6}',v))
def normalize(raw):
    result=copy.deepcopy(DEFAULTS)
    if not isinstance(raw,dict):return result
    for k,d in DEFAULTS.items():
        v=raw.get(k,d)
        if k in ENUMS and v not in ENUMS[k]:continue
        if type(v)!=type(d):continue
        if k in BOUNDS and not BOUNDS[k][0]<=v<=BOUNDS[k][1]:continue
        if k=='accent' and not valid_color(v):continue
        if k=='custom_palette':
            if set(v)!=set(d) or not all(valid_color(c) for c in v.values()):continue
        result[k]=v
    # Custom title bar is not supported in this release.
    result['native_title_bar']=True
    return result

def read_json(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def atomic_json(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.'+path.name,dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(data,f,indent=2,allow_nan=False);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def read_settings(path):
    if not Path(path).exists():return normalize({})
    return normalize(read_json(path))

def validate_request(obj):
    if not isinstance(obj,dict):raise ValueError('Request must be an object')
    if type(obj.get('date')) is not str or date.fromisoformat(obj['date']).isoformat()!=obj['date']:raise ValueError('Use YYYY-MM-DD')
    if obj.get('stage') not in ('grid','roster'):raise ValueError('Choose grid or roster stage')
    entries=obj.get('entries');
    if not isinstance(entries,list) or not 3<=len(entries)<=100:raise ValueError('Supply 3–100 entrants')
    drivers=set();grids=set()
    for e in entries:
        if not isinstance(e,dict):raise ValueError('Invalid entrant')
        for key in ('driver','team'):
            if not isinstance(e.get(key),str) or not e[key].strip():raise ValueError('Driver and constructor IDs required')
        if e['driver'] in drivers:raise ValueError('Duplicate driver')
        drivers.add(e['driver']);g=e.get('grid');status=e.get('grid_status')
        if status is not None and status!='pit_lane':raise ValueError('Invalid grid status')
        if status=='pit_lane' and g is not None:raise ValueError('Pit lane cannot have a numbered grid position')
        if g is not None:
            if type(g)!=int or not 1<=g<=len(entries) or g in grids:raise ValueError('Invalid or duplicate grid position')
            grids.add(g)
        if obj['stage']=='grid' and g is None and status!='pit_lane':raise ValueError('Grid stage requires known numbered slots or explicit Pit lane; use roster stage for unknown positions')
    return obj

def project_payload(request,active,tabs,reports=None):
    payload={'schema':1,'kind':'f1-intelligence-project','request':request,'active':active,'tabs':list(tabs)}
    if reports is not None:payload['reports']=reports
    return payload
def validate_project(obj):
    if not isinstance(obj,dict) or obj.get('kind')!='f1-intelligence-project' or obj.get('schema')!=1:raise ValueError('Unsupported project format')
    if not isinstance(obj.get('request'),dict):raise ValueError('Project request must be an object')
    r=obj['request']; entries=r.get('entries',[])
    if not isinstance(r.get('date',''),str) or r.get('stage','grid') not in ('grid','roster'):raise ValueError('Invalid draft date or stage')
    if not isinstance(entries,list) or len(entries)>1000 or any(not isinstance(e,dict) for e in entries):raise ValueError('Invalid draft roster')
    if obj.get('active') not in PAGES or not isinstance(obj.get('tabs'),list) or any(p not in PAGES for p in obj['tabs']):raise ValueError('Invalid workspace layout')
    return obj

def add_recent(items,path,limit):
    p=str(Path(path).resolve());return ([p]+[i for i in items if isinstance(i,str) and i!=p])[:limit]
