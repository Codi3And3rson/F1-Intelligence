"""Embed complete reports in saved state and restore them into the local profile.

Saved data contains report objects, never paths to be opened. Original engine
metadata is retained so a restored report can be exported without modification.
"""
import json
from collections.abc import Mapping
from pathlib import Path
from uuid import uuid4

from app.core.state import atomic_json, read_json
from app.services.engine import parse_report


REPORT_KINDS = ('forecast', 'backtest')


def snapshot_reports(paths):
    """Return validated report payloads, or refuse a save that would lose one."""
    if not isinstance(paths, Mapping):
        raise ValueError('Completed reports must be a mapping of report kinds to files.')
    snapshot = {}
    for kind, path in paths.items():
        if kind not in REPORT_KINDS:
            raise ValueError(f'Cannot save unsupported report kind: {kind!r}.')
        try:
            report = parse_report(read_json(path), kind)
            # parse_report validates display fields; retained metadata must also
            # be valid JSON before the caller attempts an atomic project save.
            json.dumps(report, allow_nan=False)
        except (OSError, ValueError, TypeError, OverflowError) as error:
            raise ValueError(
                f'Cannot save completed {kind} report from {path}: {error}. '
                'Restore the report file or run that analysis again before saving.'
            ) from error
        snapshot[kind] = report
    return snapshot


def restore_reports(payload, state_dir):
    """Restore each valid embedded report independently, returning paths/errors.

    All output paths are generated here beneath the trusted profile directory;
    no path, URI, or source metadata supplied by a saved report is followed.
    Invalid siblings are reported without preventing the valid ones loading.
    """
    if not isinstance(payload, Mapping):
        return {}, ['Saved reports must be an object containing forecast/backtest report data. '
                    'Open an intact saved project or run the analyses again.']
    restored, errors = {}, []
    destination = Path(state_dir) / 'restored' / uuid4().hex
    for kind, report in payload.items():
        if kind not in REPORT_KINDS:
            errors.append(f'Skipped unsupported saved report kind: {kind!r}.')
            continue
        try:
            parse_report(report, kind)
            path = destination / f'{kind}.json'
            atomic_json(path, report)
        except (OSError, ValueError, TypeError, OverflowError) as error:
            errors.append(f'Could not restore {kind} report: {error}. '
                          'Open an intact saved project or run that analysis again.')
            continue
        restored[kind] = path
    return restored, errors
