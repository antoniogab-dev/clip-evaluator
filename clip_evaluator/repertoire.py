"""The stored repertoire: real clips that worked (clip_evaluator/data/repertoire.json)."""

from __future__ import annotations

import json
import os
from pathlib import Path

DATA_FILE = Path(__file__).parent / "data" / "repertoire.json"

_cache: dict[tuple[str, int, int], dict] = {}


def data_path() -> Path:
    """The repertoire file: CLIP_EVALUATOR_DATA when set, else the one shipped with the package."""
    return Path(os.getenv("CLIP_EVALUATOR_DATA") or DATA_FILE)


def _empty() -> dict:
    return {"shorts": [], "long": []}


def load() -> dict:
    """The repertoire as a dict; an empty one when the file is missing, broken or not a JSON object.

    Only a valid file is cached, keyed by its path, size and modification time, so a file that is fixed or
    edited is read again."""
    path = data_path()
    try:
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        if key in _cache:
            return _cache[key]
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _empty()
    if not isinstance(data, dict):
        return _empty()
    _cache.clear()
    _cache[key] = data
    return data
