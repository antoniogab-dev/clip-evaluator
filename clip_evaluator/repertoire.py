"""The stored repertoire: real clips that worked (clip_evaluator/data/repertoire.json)."""

from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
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


def eligible(item: object) -> bool:
    """A reviewed example: has its reason written and is not marked "reviewed": false."""
    return isinstance(item, dict) and bool(item.get("why")) and item.get("reviewed", True) is not False


class RepertoireBusy(RuntimeError):
    """Another command is changing the repertoire file."""


@contextmanager
def locked(path: Path, timeout: float = 60.0, stale_after: float = 600.0):
    """Exclusive lock for a read-modify-write of the repertoire file, shared by every command that writes it.

    A ``<file>.lock`` next to it is created atomically; others wait for it (up to ``timeout``). A lock older than
    ``stale_after`` seconds is left over from a crash and is taken over."""
    lock = path.with_name(path.name + ".lock")
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > stale_after:
                    lock.unlink(missing_ok=True)
                    continue
            except OSError:
                continue
            if time.monotonic() > deadline:
                raise RepertoireBusy(f"{path} is being changed by another command ({lock} exists)")
            time.sleep(0.5)
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield
    finally:
        lock.unlink(missing_ok=True)
