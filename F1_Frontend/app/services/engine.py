"""Process protocol for the existing standalone v0.1.0 engine."""
from pathlib import Path
import json, math, sys
from app.core.state import validate_request, atomic_json

class Engine:
    def __init__(self,settings):self.settings=settings
    @property
    def root(self):return Path(self.settings['engine_root']).resolve()
    def interpreter(self):
        custom=self.settings['engine_python']
        choices=[Path(custom)] if custom else [self.root/'.venv/Scripts/python.exe',self.root/'.venv/bin/python']
        for p in choices:
            if p.is_file():return str(p.resolve())
        raise FileNotFoundError('Engine Python not found. Run the sibling engine setup.cmd or configure its Python executable.')
    def command(self,kind,output=None,request=None,years=None,stage='grid'):
        if not (self.root/'f1engine/__main__.py').is_file():raise FileNotFoundError('Standalone engine not found: '+str(self.root))
        exe=self.interpreter();s=self.settings
        args=['-m','f1engine','--data-root',str(Path(s['data_root']).resolve()),'--samples',str(s['samples']),'--seed',str(s['seed'])]
        if s['source_version']:args+=['--version',s['source_version']]
        if kind=='inspect':return exe,args+['inspect'],str(self.root)
        if kind=='history':
            return exe,[str(Path(__file__).with_name('history_worker.py').resolve()),str(self.root),str(Path(s['data_root']).resolve()),s['source_version']],str(self.root)
        if output is None:raise ValueError('Unique output path required')
        args+=['--output',str(Path(output).resolve())]
        if kind=='forecast':
            if request is None:raise ValueError('Request required')
            args+=['predict','--request',str(Path(request).resolve())]
        elif kind=='backtest':
            if not years or not 2015<=years[0]<=years[1]<=2100 or stage not in ('grid','roster'):raise ValueError('Invalid backtest years or stage')
            args+=['backtest','--from-year',str(years[0]),'--to-year',str(years[1]),'--stage',stage]
        else:raise ValueError('Unsupported operation')
        return exe,args,str(self.root)

def _number(value,minimum=0,maximum=None):
    # bool is an int subclass, but never a valid measured probability or count.
    if type(value) not in (int,float):return False
    try:return math.isfinite(value) and value>=minimum and (maximum is None or value<=maximum)
    except OverflowError:return False


def _text(value):return isinstance(value,str) and bool(value.strip())


def _history_rows(obj,key,width):
    rows=obj.get(key)
    widths=width if isinstance(width,tuple) else (width,)
    if not isinstance(rows,list) or any(not isinstance(row,list) or len(row) not in widths for row in rows):
        raise ValueError('Invalid history '+key)
    return rows


def _event_metadata(metadata,races):
    if not isinstance(metadata,dict):raise ValueError('Invalid event metadata')
    events=metadata.get('events');sources=metadata.get('sources');availability=metadata.get('availability');diagnostics=metadata.get('diagnostics')
    if not isinstance(events,dict) or not isinstance(sources,dict) or any(not isinstance(v,dict) for v in sources.values()):raise ValueError('Invalid event metadata sources or events')
    if not isinstance(diagnostics,list) or any(not isinstance(v,str) for v in diagnostics):raise ValueError('Invalid event metadata diagnostics')
    if not isinstance(availability,list) or any(not isinstance(row,dict) or any(v is not None and not isinstance(v,str) for v in row.values()) for row in availability):raise ValueError('Invalid archive availability')
    ids={str(r[0]) for r in races}
    counts={'f1db_result_rows','jolpica_entry_rows','jolpica_nondeleted_lap_rows','fia_files_indexed','fia_files_saved_verified'}
    for key,event in events.items():
        if key not in ids or not isinstance(event,dict):raise ValueError('Invalid event metadata race ID')
        if event.get('coverage_status') not in ('available','not_indexed','unavailable'):raise ValueError('Invalid event coverage status')
        tyre=event.get('tyre_nomination')
        if tyre is not None:
            if not isinstance(tyre,dict) or any(not _text(tyre.get(k)) for k in ('hard','medium','soft')):raise ValueError('Invalid tyre nomination')
            for field in ('event','source_url','published_at_utc','published_local','publisher_timezone','publication_timing'):
                if tyre.get(field) is not None and not isinstance(tyre[field],str):raise ValueError('Invalid tyre nomination '+field)
        sessions=event.get('sessions')
        if not isinstance(sessions,list):raise ValueError('Invalid event sessions')
        for session in sessions:
            if not isinstance(session,dict) or not _text(session.get('session')):raise ValueError('Invalid event session')
            for field,value in session.items():
                if field in counts:
                    if value is not None and (type(value) is not int or value<0):raise ValueError('Invalid event coverage count')
                elif value is not None and not isinstance(value,str):raise ValueError('Invalid event coverage field')


def parse_report(obj,kind):
    """Validate values consumed by the UI before accepting a completed report."""
    if kind not in ('forecast','backtest','inspect','history') or not isinstance(obj,dict) or obj.get('kind')!=kind:
        raise ValueError('Unexpected engine report kind')
    if kind=='forecast':
        for field in ('request','source'):
            if field in obj and not isinstance(obj[field],dict):raise ValueError('Invalid forecast '+field)
        if 'limitations' in obj and (not isinstance(obj['limitations'],list) or any(not isinstance(note,str) for note in obj['limitations'])):
            raise ValueError('Invalid forecast limitations')
        if 'samples' in obj and (type(obj['samples']) is not int or obj['samples']<1):raise ValueError('Invalid forecast sample count')
        rows=obj.get('results')
        if not isinstance(rows,list) or len(rows)<3 or any(not isinstance(r,dict) for r in rows):
            raise ValueError('Invalid forecast results')
        n=len(rows);drivers=set();mat=[]
        for r in rows:
            if not _text(r.get('driver')) or not _text(r.get('team')):raise ValueError('Missing forecast entrant IDs')
            if r['driver'] in drivers:raise ValueError('Duplicate forecast drivers')
            drivers.add(r['driver'])
            p=r.get('position_probabilities')
            if not isinstance(p,list) or len(p)!=n or any(not _number(v,0,1) for v in p) or abs(sum(p)-1)>1e-6:
                raise ValueError('Invalid position distribution')
            if any(not _number(r.get(k),0,1) for k in ('win','podium','separate_retirement_indicator_probability')) or not _number(r.get('expected_position'),1,n):
                raise ValueError('Invalid forecast values')
            if abs(r['win']-p[0])>1e-6 or abs(r['podium']-sum(p[:3]))>1e-6 or abs(r['expected_position']-sum((i+1)*v for i,v in enumerate(p)))>1e-6:
                raise ValueError('Inconsistent forecast values')
            mat.append(p)
        if any(abs(sum(row[j] for row in mat)-1)>1e-6 for j in range(n)):raise ValueError('Invalid rank normalization')
        if not _text(obj.get('training_through')):raise ValueError('Missing forecast training cutoff')
    elif kind=='backtest':
        summary=obj.get('summary')
        if not isinstance(summary,dict) or not summary:raise ValueError('Missing backtest summary')
        if type(obj.get('evaluated')) is not int or obj['evaluated']<1:raise ValueError('Invalid backtest race count')
        for model,metrics in summary.items():
            if not _text(model) or not isinstance(metrics,dict):raise ValueError('Invalid backtest model summary')
            if any(not _number(metrics.get(k)) for k in ('winner_log_loss','winner_brier','ranked_probability_score','rank_mae')) or not _number(metrics.get('top_pick_correct'),0,1):
                raise ValueError('Invalid backtest metrics')
    elif kind=='inspect':
        if type(obj.get('races')) is not int or obj['races']<0 or type(obj.get('usable')) is not int or not 0<=obj['usable']<=obj['races']:
            raise ValueError('Invalid database coverage')
        if not _text(obj.get('latest')) or not isinstance(obj.get('source'),dict) or not _text(obj['source'].get('attribution')):
            raise ValueError('Missing database source or latest date')
    elif kind=='history':
        # Four-column historical payloads predate explicit source position text.
        races=_history_rows(obj,'races',6);results=_history_rows(obj,'results',5);grids=_history_rows(obj,'grids',(4,5))
        for r in races:
            if any(type(r[i]) is not int for i in (0,1,2)) or not _text(r[3]) or not _text(r[4]) or (r[5] is not None and not isinstance(r[5],str)):
                raise ValueError('Invalid historical race')
        if len({r[0] for r in races})!=len(races):raise ValueError('Duplicate historical race IDs')
        for r in results+grids:
            if type(r[0]) is not int or not _text(r[1]) or not _text(r[2]) or (r[3] is not None and type(r[3]) is not int):
                raise ValueError('Invalid historical entrant')
        if any(r[4] is not None and not isinstance(r[4],str) for r in results+grids if len(r)>4):raise ValueError('Invalid historical status')
        if 'event_metadata' in obj:_event_metadata(obj['event_metadata'],races)
    return obj
