"""Read-only query worker. Run with engine interpreter, never via shell."""
import sys,json,sqlite3
import os
from pathlib import Path

def main():
    root,data,version=sys.argv[1:4];sys.path.insert(0,root)
    from f1engine.data import read_source
    from event_metadata import load_event_metadata
    db,prov=read_source(Path(data),Path(os.getenv('F1_ENGINE_CACHE', Path(root)/'cache')),version or None)
    with sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True) as con:
        races=con.execute('SELECT id,year,round,date,circuit_id,circuit_layout_id FROM race ORDER BY date,id').fetchall()
        results=con.execute("SELECT race_id,driver_id,constructor_id,position_display_order,position_text FROM race_data WHERE type='RACE_RESULT' ORDER BY race_id,position_display_order").fetchall()
        grids=con.execute("SELECT race_id,driver_id,constructor_id,position_number,position_text FROM race_data WHERE type='STARTING_GRID_POSITION' ORDER BY race_id,position_display_order").fetchall()
    metadata=load_event_metadata(Path(data),races)
    print(json.dumps({'kind':'history','source':prov,'races':races,'results':results,'grids':grids,'event_metadata':metadata},allow_nan=False))
if __name__=='__main__':main()
