"""Opt-in actual CLI integration. Set F1_TEST_DATA and F1_TEST_ENGINE."""
import os,sys,subprocess,json
from pathlib import Path
import pytest
from app.core.state import normalize,atomic_json
from app.services.engine import Engine,parse_report

@pytest.mark.skipif(not (os.getenv('F1_TEST_DATA') and os.getenv('F1_TEST_ENGINE')),reason='Provide local data and standalone engine paths')
def test_real_cli(tmp_path):
    s=normalize({'data_root':os.environ['F1_TEST_DATA'],'engine_root':os.environ['F1_TEST_ENGINE'],'engine_python':os.getenv('F1_TEST_PYTHON',sys.executable),'samples':512})
    e=Engine(s)
    def run(kind,**kw):
        exe,args,cwd=e.command(kind,**kw);p=subprocess.run([exe,*args],cwd=cwd,capture_output=True,text=True,check=True,timeout=120);return parse_report(json.loads(Path(kw['output']).read_text()) if kind in ('forecast','backtest') else json.loads(p.stdout),kind)
    info=run('inspect');assert info['usable']>0
    hist=run('history');assert len(hist['races'])>=info['races']
    race=next(r for r in reversed(hist['races']) if r[1]>=2025 and 3<=len([g for g in hist['grids'] if g[0]==r[0]])<=100)
    entries=[{'driver':g[1],'team':g[2],'grid':None} for g in hist['grids'] if g[0]==race[0]];req=tmp_path/'request.json';atomic_json(req,{'date':race[3],'stage':'roster','entries':entries});report=run('forecast',output=tmp_path/'forecast.json',request=req);assert report['training_through']<race[3] and len(report['results'])==len(entries)
    b=run('backtest',output=tmp_path/'backtest.json',years=(2025,2025),stage='grid');assert b['evaluated']>0 and 'adaptive' in b['summary']
    print('Actual source:',info['races'],'races since 2014;',len(hist['races']),'total races;',len(report['results']),'forecast entrants;',b['evaluated'],'backtested races.')
