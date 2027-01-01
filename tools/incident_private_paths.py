"""Keep mutable incident-processing state outside the public site checkout."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping


def private_state_root(repository_root: Path, environ: Mapping[str, str] | None = None) -> Path:
    settings = os.environ if environ is None else environ
    configured = settings.get('OOF_INCIDENT_PRIVATE_ROOT', '').strip()
    if not configured:
        # An absent directory permits read-only imports but cannot persist state.
        absent = repository_root.resolve().parent / '.oof-incident-private-state-not-configured'
        if absent.exists():
            raise ValueError('Unconfigured private-state sentinel unexpectedly exists')
        return absent
    path = Path(configured).expanduser()
    if not path.is_absolute():
        raise ValueError('OOF_INCIDENT_PRIVATE_ROOT must be an absolute path')
    path = path.resolve()
    root = repository_root.resolve()
    if path == root or root in path.parents:
        raise ValueError('Private incident state must be outside the public repository')
    if not path.is_dir():
        raise ValueError('Private incident state directory does not exist')
    return path


def require_private_state(repository_root: Path, environ: Mapping[str, str] | None = None) -> Path:
    settings = os.environ if environ is None else environ
    if not settings.get('OOF_INCIDENT_PRIVATE_ROOT', '').strip():
        raise RuntimeError('OOF_INCIDENT_PRIVATE_ROOT is required for incident state changes')
    path = private_state_root(repository_root, settings)
    names = ('candidate-queue.json', 'sync-state.json', 'manual-inbox.json',
             'human-review-queue.json', 'knowledge-reassessment-state.json')
    missing = [name for name in names if not (path / name).is_file()]
    if missing:
        raise RuntimeError('Private incident state is incomplete: ' + ', '.join(missing))
    if any((path / name).is_symlink() for name in names):
        raise RuntimeError('Private incident state files must not be symbolic links')
    return path
