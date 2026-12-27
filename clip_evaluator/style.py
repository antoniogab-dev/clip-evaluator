"""Which edit style the popular videos in the repertoire use, measured from the videos themselves.

    python -m clip_evaluator.style --format short

For each reviewed example in the repertoire, downloads a small copy of the video (video only: 240p, or the smallest
stream when there is none; deleted right after), and measures with ffmpeg:

* ``gray_share``: share of the video in black and white (one frame per second, colour saturation near zero);
* ``cuts_per_min``: hard cuts and fast reframes per minute (ffmpeg scene changes).

The numbers are saved next to each example ("style") and ``style_hint(fmt)`` turns them into a suggestion, weighted
by views: the model ("ruptura" when the hits are largely black and white, "limpo" otherwise) and the edit level
("subtle", "bold" or "max", from how often the hits cut).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Iterable, Optional

from .repertoire import data_path, eligible, load, locked
from .search import enabled as search_enabled

logger = logging.getLogger(__name__)

# A frame counts as black and white under this average saturation (ffmpeg signalstats SATAVG, 8-bit scale).
GRAY_SATURATION = 8.0
# A video counts as black and white ("ruptura") when at least this share of it is.
GRAY_VIDEO_SHARE = 0.3
# ffmpeg scene score that counts as a cut.
SCENE_THRESHOLD = 0.3
# Cuts per minute: under LEVELS[0] is subtle, under LEVELS[1] is bold, above is max.
LEVELS = (6.0, 14.0)
# Video only (no audio track): 240p when there is one, else the smallest video stream.
VIDEO_FORMAT = "bv[height<=240][ext=mp4]/bv[height<=240]/wv"


def _run(command: list[str], timeout: float) -> str:
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, encoding="utf-8",
                            errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"{command[0]} failed: {result.stderr[-300:]}")
    return result.stdout + result.stderr


def measure_file(path: Path, timeout: float = 300) -> dict:
    """gray_share and cuts_per_min of a local video file."""
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    stats = _run([ffmpeg, "-hide_banner", "-nostats", "-i", str(path), "-an", "-vf",
                  "fps=1,scale=160:-2,signalstats,metadata=print:key=lavfi.signalstats.SATAVG", "-f", "null", "-"],
                 timeout)
    saturations = [float(v) for v in re.findall(r"lavfi\.signalstats\.SATAVG=([\d.]+)", stats)]
    scenes = _run([ffmpeg, "-hide_banner", "-nostats", "-i", str(path), "-an", "-vf",
                   f"scale=160:-2,select='gt(scene,{SCENE_THRESHOLD})',metadata=print", "-f", "null", "-"], timeout)
    cuts = len(re.findall(r"lavfi\.scene_score=", scenes))
    seconds = len(saturations)  # one sample per second
    if not seconds:
        raise RuntimeError("no frames read")
    return {
        "gray_share": round(sum(1 for s in saturations if s < GRAY_SATURATION) / seconds, 3),
        "cuts_per_min": round(cuts / (seconds / 60), 2),
        "seconds": seconds,
    }


def _find_url(item: dict) -> Optional[str]:
    """The example's video: its "url", else a YouTube search by title and channel (only while
    CLIP_EVALUATOR_SEARCH is on)."""
    if item.get("url"):
        return item["url"]
    if not search_enabled():
        return None
    import yt_dlp

    query = f"ytsearch1:{item.get('title', '')} {item.get('channel', '')}".strip()
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": "in_playlist",
                           "socket_timeout": 20}) as ydl:
        info = ydl.extract_info(query, download=False) or {}
    entries = [e for e in info.get("entries") or [] if e and e.get("id")]
    if not entries or not _same_video(item, entries[0]):
        return None  # the first result is not clearly this example: better unmeasured than the wrong clip
    return f"https://www.youtube.com/watch?v={entries[0]['id']}"


def _norm(text: str) -> str:
    """Lower case without accents or punctuation; letters of any script are kept ("é" -> "e", "人生" stays)."""
    import unicodedata

    text = "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c)).casefold()
    return " ".join("".join(c if c.isalnum() else " " for c in text).split())


def _same_channel(item: dict, found: dict) -> bool:
    """The result's channel is the entry's: the same name, one of the entry's "channel_aliases", or a whole part of
    a name such as "TV Cultura - Provoca" (never a longer name such as "Provoca Fans")."""
    wanted = {_norm(n) for n in [item.get("channel", "")] + list(item.get("channel_aliases") or [])} - {""}
    if not wanted:
        return True  # the entry names no channel
    name = found.get("channel") or found.get("uploader") or ""
    parts = {_norm(name)} | {_norm(p) for p in re.split(r"\s+[-|–—:]\s+", name)}
    return bool(wanted & parts)


def _same_video(item: dict, found: dict) -> bool:
    """A search result stands for the entry only if its title and channel match and, when both are known, its
    length is close to the entry's."""
    title = _norm(item.get("title", ""))
    if not title or _norm(found.get("title", "")) != title:
        return False
    if not _same_channel(item, found):
        return False
    return _close_length(item.get("seconds"), found.get("duration"))


def _close_length(expected, actual) -> bool:
    """True unless both lengths are known and differ by more than 10 s and 20%."""
    if not expected or not actual:
        return True
    return abs(float(actual) - float(expected)) <= max(10.0, 0.2 * float(expected))


def measure_url(url: str, timeout: float = 300) -> dict:
    """Downloads a small copy of the video into a temporary folder, measures it and deletes it."""
    import yt_dlp

    with tempfile.TemporaryDirectory(prefix="clip-evaluator-") as folder:
        opts = {"quiet": True, "no_warnings": True, "noprogress": True, "format": VIDEO_FORMAT, "socket_timeout": 20,
                "outtmpl": os.path.join(folder, "video.%(ext)s"), "noplaylist": True}
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
        files = list(Path(folder).glob("video.*"))
        if not files:
            raise RuntimeError("download produced no file")
        return measure_file(files[0], timeout)


def _identity(item: dict) -> tuple:
    """What identifies the video an entry stands for."""
    return (item.get("title"), item.get("channel"), item.get("url"))


def level_for(cuts_per_min: float) -> str:
    return "subtle" if cuts_per_min < LEVELS[0] else "bold" if cuts_per_min < LEVELS[1] else "max"


def recommend(measured: Iterable[dict]) -> Optional[dict]:
    """Turns measured examples ({"views", "style": {...}}) into {"model", "level", ...}; None without data.

    Each example weighs by its views, so the biggest hits count most."""
    rows = [(max(1, int(i.get("views") or 1)), i["style"]) for i in measured
            if isinstance(i.get("style"), dict) and "gray_share" in i["style"]]
    if not rows:
        return None
    total = sum(w for w, _ in rows)
    gray = sum(w for w, s in rows if s["gray_share"] >= GRAY_VIDEO_SHARE) / total
    ordered = sorted(rows, key=lambda r: r[1]["cuts_per_min"])
    half, running, cuts = total / 2, 0, ordered[-1][1]["cuts_per_min"]
    for weight, style in ordered:  # weighted median
        running += weight
        if running >= half:
            cuts = style["cuts_per_min"]
            break
    model = "ruptura" if gray > 0.5 else "limpo"
    level = level_for(cuts)
    return {
        "model": model,
        "level": level,
        "gray_weight": round(gray, 2),
        "cuts_per_min": cuts,
        "examples": len(rows),
        "why": (f"{round(gray * 100)}% of the views in {len(rows)} measured hits are in black-and-white videos; "
                f"half of those views cut {cuts:g} times a minute or less."),
    }


def style_hint(fmt: str = "short") -> Optional[dict]:
    """The suggested model and edit level for a format, from the measured repertoire; None if not measured.

    Only examples that are reviewed right now count: one marked "reviewed": false or with its reason cleared
    stops counting even if it was measured before."""
    items = load().get("long" if fmt == "long" else "shorts") or []
    return recommend(i for i in items if eligible(i) and _current(i))


def _current(item: dict) -> bool:
    """The saved metrics describe the entry's video: measured from its current url (when it has one), and the
    measured length still agrees with the entry's length (a corrected length makes old metrics stale)."""
    style = item.get("style")
    return (isinstance(style, dict) and bool(item.get("url")) and style.get("url") == item["url"]
            and _close_length(item.get("seconds"), style.get("seconds")))


def main(argv: list[str] | None = None) -> int:
    from .update import _read, _write_atomic

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--format", dest="fmt", choices=("short", "long"), default="short")
    parser.add_argument("--again", action="store_true", help="measure examples that were already measured")
    args = parser.parse_args(argv)
    section = "long" if args.fmt == "long" else "shorts"

    path = data_path()
    items = _read(path).get(section) or []
    results: dict[tuple, dict] = {}
    for item in items:
        if not eligible(item):
            continue
        if item.get("style") and _current(item) and not args.again:
            continue  # already measured from this url (a corrected url is measured again)
        title = item.get("title", "")
        try:
            url = _find_url(item)
            if not url:
                print(f"not found: {title}" if search_enabled() else
                      f"skipped: {title} (no url, and CLIP_EVALUATOR_SEARCH is off)")
                continue
            style = measure_url(url)
        except Exception as exc:  # noqa: BLE001 - one video failing must not stop the rest
            print(f"failed: {title} ({type(exc).__name__}: {str(exc)[:120]})")
            continue
        if not _close_length(item.get("seconds"), style.get("seconds")):
            print(f"not saved: {title} (the video at {url} lasts {style.get('seconds')}s, the entry says "
                  f"{item.get('seconds')}s: probably another clip)")
            continue
        style["measured_at"] = time.strftime("%Y-%m-%d")
        style["url"] = url
        # Remember which entry this was measured for, to apply it only if that entry is still the same video.
        results[_identity(item)] = {"url": url, "style": style}
        print(f"{title}: {round(style['gray_share'] * 100)}% black and white, {style['cuts_per_min']} cuts/min")

    applied: set[tuple] = set()
    with locked(path):  # read again under the shared lock: keep edits made while measuring
        data = _read(path)
        for item in data.get(section) or []:
            # Each measurement belongs to the entry it was taken for (same title, channel and url).
            key = _identity(item) if isinstance(item, dict) else None
            result = results.get(key) if key else None
            if result is None or not eligible(item):
                continue
            item["url"] = result["url"]  # may give a url-less entry its url: count it under the key it had
            item["style"] = result["style"]
            applied.add(key)
        if applied:
            _write_atomic(path, data)  # nothing measured: the file is left untouched
    skipped = len(results.keys() - applied)
    if skipped:
        print(f"{skipped} measurement(s) not saved: their entries changed while measuring")
    hint = recommend(i for i in data.get(section) or [] if eligible(i) and _current(i))
    print(json.dumps(hint, ensure_ascii=False, indent=2) if hint else "nothing measured yet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
