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
    """The repertoire file: CLIP_EVALUATOR_DATA when set, else the one shipped with the package.

    A symlink is followed to the real file, so every command reads, locks and replaces the same shared file
    instead of replacing the link with a copy."""
    return Path(os.getenv("CLIP_EVALUATOR_DATA") or DATA_FILE).resolve()


def _empty() -> dict:
    return {"shorts": [], "long": []}


def load() -> dict:
    """The repertoire as a dict; an empty one when the file is missing, broken or not a JSON object.

    Only a valid file is cached, keyed by its path, size and modification time, so a file that is fixed or
    edited is read again. A path that cannot be resolved (such as a looping symlink) also gives the empty one."""
    try:
        path = data_path()
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        if key in _cache:
            return _cache[key]
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, RuntimeError, ValueError):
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


def _try_lock(handle) -> bool:
    """A non-blocking operating-system lock on the open file; the OS drops it when the owner exits or crashes."""
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except (BlockingIOError, PermissionError) as exc:
        if os.name == "nt" or isinstance(exc, BlockingIOError):
            return False  # held by another writer
        raise


def _unlock(handle) -> None:
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def locked(path: Path, timeout: float = 60.0):
    """Exclusive lock for a read-modify-write of the repertoire file, shared by every command that writes it.

    Uses an operating-system lock on ``<file>.lock``: it is held only while its owner runs (a crashed owner releases
    it), so no lock is ever removed by age, and the lock file itself is never deleted. A new lock file gets the
    repertoire's group and read/write permissions (its creator always keeps read/write), so every account that may write the repertoire may also open its lock. Others wait up to
    ``timeout`` seconds, then get RepertoireBusy. Errors such as no permission to create the file propagate."""
    lock = path.with_name(path.name + ".lock")
    deadline = time.monotonic() + timeout
    created = not lock.exists()
    with open(lock, "a+b") as handle:
        if created and os.name != "nt" and path.exists():
            # the lock file opens for the same accounts as the repertoire it guards (not wider): its group and
            # read/write bits, while its creator keeps read/write access to it
            info = path.stat()
            try:
                os.chown(lock, -1, info.st_gid)
            except OSError:
                pass
            try:
                os.chmod(lock, (info.st_mode & 0o666) | 0o600)
            except OSError:
                pass
        if os.name == "nt" and handle.seek(0, os.SEEK_END) == 0:
            handle.write(b"\0")  # msvcrt locks a byte range: make sure the byte exists
            handle.flush()
        while not _try_lock(handle):
            if time.monotonic() > deadline:
                raise RepertoireBusy(f"{path} is being changed by another command (lock held on {lock})")
            time.sleep(0.5)
        try:
            yield
        finally:
            _unlock(handle)
