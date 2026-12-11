"""Read-only source adapter. Never edits F1-001 assets."""
from dataclasses import dataclass
from pathlib import Path
from datetime import date
import hashlib, json, sqlite3, zipfile, os, tempfile, shutil

@dataclass(frozen=True)
class Entry:
    driver: str
    team: str
    grid: int | None = None
    grid_status: str | None = None

@dataclass(frozen=True)
class Race:
    id: int
    year: int
    round: int
    date: str
    circuit: str
    layout: str
    entries: tuple[Entry, ...]
    results: tuple[tuple[str,str,int,str,bool], ...] # driver, team, display order, status, retirement flag

    def usable(self):
        roster={(e.driver,e.team) for e in self.entries}
        actual={(r[0],r[1]) for r in self.results}
        return (len(self.entries)>=3 and len(roster)==len(self.entries)==len({e.driver for e in self.entries}) and
                len(actual)==len(self.results) and roster==actual and sum(r[2]==1 and r[3]=='1' for r in self.results)==1 and
                {r[2] for r in self.results}==set(range(1,len(self.results)+1)))

def sha256(path):
    with open(path,'rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def read_source(root, cache, version=None):
    root=Path(root).resolve(); cache=Path(cache).resolve()
    manifest=root/'MANIFESTS'/'F1-SRC-008.json'
    records=json.loads(manifest.read_text(encoding='utf-8-sig'))
    rows=[r for r in records if r.get('status')=='VERIFIED' and r.get('local_path','').endswith('f1db-sqlite.zip') and (version is None or r.get('version')==version)]
    if len(rows)!=1: raise ValueError('Select exactly one verified F1DB release with --version; found '+str(len(rows)))
    r=rows[0]; source=(root/r['local_path']).resolve()
    if not source.is_relative_to(root): raise ValueError('Source path escapes F1 root')
    if r.get('license')!='CC BY 4.0': raise ValueError('Unexpected source license; review before use')
    digest=sha256(source)
    if digest!=r['sha256'] or source.stat().st_size!=r['bytes']: raise ValueError('F1DB archive hash/size mismatch')
    cache.mkdir(parents=True,exist_ok=True); dest=cache/(digest+'.sqlite')
    # Re-verify extracted cache against archive content each time, no implicit trust.
    with zipfile.ZipFile(source) as z:
        members=[i for i in z.infolist() if not i.is_dir() and i.filename.endswith(('.db','.sqlite'))]
        if len(members)!=1 or members[0].file_size>2_000_000_000: raise ValueError('Unexpected database archive')
        with z.open(members[0]) as f: expected=hashlib.file_digest(f,'sha256').hexdigest()
        if not dest.exists() or sha256(dest)!=expected:
            fd,tmp=tempfile.mkstemp(dir=cache); os.close(fd)
            try:
                with z.open(members[0]) as f,open(tmp,'wb') as out: shutil.copyfileobj(f,out)
                if sha256(tmp)!=expected: raise ValueError('Database extraction mismatch')
                os.replace(tmp,dest)
            finally:
                if os.path.exists(tmp): os.unlink(tmp)
    provenance={k:r.get(k) for k in ('source_id','version','license','url','published_at_utc','retrieved_at_utc','sha256')}
    provenance['database_sha256']=expected
    provenance['attribution']='F1DB (https://github.com/f1db/f1db), CC BY 4.0; derived forecasts are modified data.'
    provenance['historical_availability']='UNVERIFIED_RETROSPECTIVE_RELEASE'
    return dest,provenance

def load_races(db, since=2014):
    con=sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro',uri=True)
    try:
        if con.execute('PRAGMA quick_check').fetchone()[0]!='ok': raise ValueError('SQLite integrity failure')
        events=con.execute('SELECT id,year,round,date,circuit_id,circuit_layout_id FROM race WHERE year>=? ORDER BY date,id',(since,)).fetchall()
        grid={}; result={}
        for rid,kind,d,t,p,order,status,reason in con.execute('''SELECT d.race_id,d.type,d.driver_id,d.constructor_id,d.position_number,d.position_display_order,d.position_text,d.race_reason_retired FROM race_data d JOIN race r ON r.id=d.race_id WHERE r.year>=? AND d.type IN ('STARTING_GRID_POSITION','RACE_RESULT') ORDER BY d.race_id,d.type,d.position_display_order''',(since,)):
            if kind=='STARTING_GRID_POSITION': grid.setdefault(rid,[]).append(Entry(d,t,p if p and p>0 else None,'pit_lane' if status=='PL' else None))
            else: result.setdefault(rid,[]).append((d,t,order,status,bool(reason) or status=='DNF'))
        return [Race(*event,tuple(grid.get(event[0],[])),tuple(result.get(event[0],[]))) for event in events]
    finally: con.close()

def validate_request(obj, entries=None):
    """Validate both CLI requests and direct forecast calls before cutoff filtering."""
    if not isinstance(obj,dict): raise ValueError('Request must be an object')
    cutoff=obj.get('date')
    # Chronological comparisons below use ISO strings, so alternate ISO forms
    # (basic dates and week dates) must never reach the forecasting loop.
    if not isinstance(cutoff,str) or date.fromisoformat(cutoff).isoformat()!=cutoff:
        raise ValueError('Use YYYY-MM-DD for the forecast date')
    if obj.get('stage') not in ('grid','roster'): raise ValueError('Choose grid or roster stage')
    if entries is not None and 'entries' in obj:
        _,declared=validate_request(obj)
        if not isinstance(entries,(list,tuple)) or tuple(entries)!=declared:
            raise ValueError('Supplied entries disagree with request entries')
    if entries is None:
        rows=obj.get('entries')
        if not isinstance(rows,list) or any(not isinstance(e,dict) for e in rows):
            raise ValueError('Entries must be a list of entrant objects')
        entries=tuple(Entry(e.get('driver'),e.get('team'),e.get('grid'),e.get('grid_status')) for e in rows)
    if not isinstance(entries,(tuple,list)) or not 3<=len(entries)<=100:
        raise ValueError('Supply 3-100 entrants')
    drivers=set();grids=set()
    for e in entries:
        if not isinstance(e,Entry) or any(not isinstance(v,str) or not v.strip() for v in (e.driver,e.team)):
            raise ValueError('Driver and constructor IDs required')
        if e.driver in drivers: raise ValueError('Duplicate driver')
        drivers.add(e.driver)
        if e.grid_status not in (None,'pit_lane'):
            raise ValueError('Invalid grid status; use pit_lane only for a recorded pit-lane assignment')
        if e.grid_status=='pit_lane' and e.grid is not None:
            raise ValueError('Pit-lane entrant cannot also have a numbered grid position')
        if e.grid is not None:
            if type(e.grid)!=int or not 1<=e.grid<=len(entries) or e.grid in grids:
                raise ValueError('Invalid or duplicate grid position')
            grids.add(e.grid)
        elif obj['stage']=='grid' and e.grid_status!='pit_lane':
            raise ValueError('Grid stage requires a complete grid of known slots or explicit pit_lane assignments; use roster stage for unknown positions')
    return obj,tuple(entries)


def load_request(path):
    return validate_request(json.loads(Path(path).read_text(encoding='utf-8-sig')))
