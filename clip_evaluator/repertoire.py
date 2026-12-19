"""The stored repertoire: real clips that worked (clip_evaluator/data/repertoire.json)."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

DATA_FILE = Path(__file__).parent / "data" / "repertoire.json"


@lru_cache(maxsize=1)
def load() -> dict:
    """The repertoire as a dict; an empty one when the file is missing or broken."""
    path = Path(os.getenv("CLIP_EVALUATOR_DATA") or DATA_FILE)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"shorts": [], "long": []}
