import json,sys
from pathlib import Path
import pytest
from app.core.state import normalize,atomic_json,read_json,validate_request,project_payload,validate_project,add_recent,PAGES
from app.services.engine import Engine,parse_report

def request():return {'date':'2026-01-01','stage':'grid','entries':[{'driver':str(i),'team':'team','grid':i} for i in range(1,4)]}
def test_settings_defaults():
    assert len(PAGES)==len(set(PAGES))==13 and 'Replay Lab' in PAGES
    assert normalize({})['theme']=='Dark'
def test_settings_invalid():
    s=normalize({'scale':900,'theme':'bad','samples':True,'accent':'red','native_title_bar':False});assert s['scale']==100 and s['theme']=='Dark' and s['samples']==8192 and s['native_title_bar']
def test_palette_validation():assert normalize({'custom_palette':{'text':'bad'}})['custom_palette']['text']=='#E5ECF4'
def test_settings_roundtrip(tmp_path):
    p=tmp_path/'x.json';s=normalize({'theme':'Light','autosave_interval':7});atomic_json(p,s);assert read_json(p)==s
@pytest.mark.parametrize('mutation',[lambda r:r.update(date='no'),lambda r:r.update(stage='bad'),lambda r:r['entries'][1].update(driver='1'),lambda r:r['entries'][1].update(grid=1),lambda r:r['entries'][1].update(grid=None),lambda r:r['entries'][1].update(team='')])
def test_bad_request(mutation):
    r=request();mutation(r)
    with pytest.raises(ValueError):validate_request(r)
def test_roster():
    r=request();r['stage']='roster';r['entries'][0]['grid']=None;assert validate_request(r)==r
def test_project():assert validate_project(project_payload(request(),PAGES[0],[PAGES[0]]))['schema']==1
def test_recent(tmp_path):
    a=tmp_path/'a';b=tmp_path/'b';assert add_recent(add_recent([],a,1),b,1)==[str(b.resolve())]
def test_engine_command(tmp_path):
    (tmp_path/'f1engine').mkdir();(tmp_path/'f1engine/__main__.py').touch();s=normalize({'engine_root':str(tmp_path),'engine_python':sys.executable,'data_root':str(tmp_path),'source_version':'v1'});e=Engine(s);exe,args,cwd=e.command('forecast',tmp_path/'out.json',tmp_path/'request.json');assert args[-3:]==['predict','--request',str(tmp_path/'request.json')] and '--version' in args and cwd==str(tmp_path)
def test_forecast_valid():
    rows=[{'driver':str(i),'team':'team','win':1/3,'podium':1.,'expected_position':2.,'position_probabilities':[1/3]*3,'separate_retirement_indicator_probability':.1} for i in range(3)];d={'kind':'forecast','training_through':'2025-12-01','results':rows};assert parse_report(d,'forecast')==d;rows[0]['win']=.9
    with pytest.raises(ValueError):parse_report(d,'forecast')
def test_rank_normalization():
    rows=[{'driver':str(i),'team':'team','win':1.,'podium':1.,'expected_position':1.,'position_probabilities':[1.,0.,0.],'separate_retirement_indicator_probability':.1} for i in range(3)]
    with pytest.raises(ValueError,match='rank normalization'):parse_report({'kind':'forecast','training_through':'2025-12-01','results':rows},'forecast')
