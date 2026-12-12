"""Windowed installation entry point. Machine-specific paths stay in local.json."""
import json
import os
from pathlib import Path
import sys

from app.core.state import atomic_json
from main import main

base = Path(__file__).resolve().parent.parent
config = json.loads((base / 'local.json').read_text(encoding='utf-8-sig'))
profile = Path(config['profile'])
profile.mkdir(parents=True, exist_ok=True)
settings = profile / 'settings.json'
if not settings.exists():
    atomic_json(settings, dict(data_root=config['data'], engine_python=config['engine_python'],
                               engine_root=str(base / 'F1_Prediction_Engine'),
                               project_location=config['replays']))
os.environ.update(F1_ENGINE_CACHE=config['cache'], PYTHONDONTWRITEBYTECODE='1',
                  F1_ASK_ENABLED='1', F1_ASK_EVIDENCE=config.get('evidence', ''),
                  F1_ASK_SERVER=config.get('server', ''), F1_ASK_MODEL=config.get('model', ''))
os.environ.pop('F1_ASK_PORT', None)
sys.argv.extend(['--state-dir', str(profile)])
raise SystemExit(main())
