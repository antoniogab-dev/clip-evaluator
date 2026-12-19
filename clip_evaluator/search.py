"""Looks up, on the spot, the videos on the same theme that worked on YouTube.

Two lists per theme: the most viewed of all time (relevance search, sorted by views) and what is working now
(search sorted by upload date, then by views). yt-dlp only reads the result list (nothing is downloaded), and the
result is cached for a few days so each clip does not repeat the search. Any failure (no internet, YouTube
blocking) returns empty lists: the evaluator carries on with the stored repertoire.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from pathlib import Path
from typing import Callable, Iterable, Optional
from urllib.parse import quote_plus

logger = logging.getLogger(__name__)

# Length ranges per format, in seconds.
LENGTHS = {
    "short": (15, 180),
    "tiktok": (60, 240),
    "long": (300, 3600),
}
SUFFIX = {"short": "shorts", "tiktok": "shorts", "long": "corte podcast"}
RESULTS = 40


def _cache_days() -> float:
    return float(os.getenv("CLIP_EVALUATOR_CACHE_DAYS", "3"))


def _min_recent_views() -> int:
    """A recent video only counts as "working" with at least this many views."""
    return int(os.getenv("CLIP_EVALUATOR_MIN_RECENT_VIEWS", "1000"))


def niche() -> str:
    """A word that places the search in the channel's subject ("filosofia"), so it does not bring music videos
    and the like. CLIP_EVALUATOR_NICHE, else the repertoire's "niche"; empty turns it off."""
    value = os.getenv("CLIP_EVALUATOR_NICHE")
    if value is not None:
        return value.strip()
    from .repertoire import load

    return str(load().get("niche") or "").strip()


def enabled() -> bool:
    return os.getenv("CLIP_EVALUATOR_SEARCH", "on").lower() not in {"off", "0", "false", "no"}


def _cache_dir() -> Path:
    return Path(os.getenv("CLIP_EVALUATOR_CACHE") or Path.home() / ".cache" / "clip-evaluator")


def _youtube_search(query: str, socket_timeout: float = 20.0) -> list[dict]:
    import yt_dlp  # only when the search runs: the package works without it

    # Bounded network calls: each request gives up after socket_timeout and is not retried, so the search
    # thread finishes soon after theme_examples() stops waiting for it.
    opts = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist", "skip_download": True,
            "socket_timeout": socket_timeout, "retries": 0, "extractor_retries": 0}
    if query.startswith("http"):
        opts["playlistend"] = RESULTS
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(query, download=False) or {}
    found = []
    for entry in info.get("entries") or []:
        if not entry:
            continue
        found.append({
            "id": entry.get("id"),
            "title": (entry.get("title") or "").strip(),
            "channel": entry.get("channel") or entry.get("uploader") or "",
            "views": entry.get("view_count"),
            "seconds": entry.get("duration"),
        })
    return found


def _pick(items: Iterable[dict], fmt: str, limit: int, min_views: int = 0) -> list[dict]:
    if limit <= 0:
        return []
    low, high = LENGTHS.get(fmt, LENGTHS["short"])
    good = [i for i in items if isinstance(i.get("views"), int) and isinstance(i.get("seconds"), (int, float))
            and low <= i["seconds"] <= high and i.get("title") and i["views"] >= min_views]
    good.sort(key=lambda i: -i["views"])
    seen, picked = set(), []
    for item in good:
        key = item["title"].lower()[:60]
        if key in seen:
            continue
        seen.add(key)
        picked.append({**item, "seconds": int(item["seconds"])})
        if len(picked) >= limit:
            break
    return picked


def _safe(search: Callable[[str], list[dict]], query: str) -> list[dict]:
    try:
        return search(query)
    except Exception as exc:  # noqa: BLE001 - no internet or blocked: carry on without it
        logger.warning("clip-evaluator: search %r failed (%s)", query, type(exc).__name__)
        return []


def theme_examples(theme: str, fmt: str = "short", limit: int = 6, timeout: float = 45.0,
                   search: Optional[Callable[[str], list[dict]]] = None) -> dict:
    """{"theme", "all_time": [...], "recent": [...]} for the theme; empty lists when the search fails.

    The cache keeps the raw search results, keyed by the full query (theme, niche and format); the limit and
    the recent-views threshold are applied after reading it, so each caller gets its own settings.
    ``search`` replaces the YouTube search (tests)."""
    theme = " ".join((theme or "").split())[:120]
    empty = {"theme": theme, "all_time": [], "recent": []}
    if not theme or not enabled() or limit <= 0:
        return empty
    query = " ".join(p for p in (theme, niche(), SUFFIX.get(fmt, "")) if p)
    key = hashlib.sha1(f"{fmt}|{query.lower()}".encode()).hexdigest()[:16]
    cached = _cache_dir() / f"{key}.json"

    def result(raw: dict) -> dict:
        return {"theme": theme, "all_time": _pick(raw.get("all_time") or [], fmt, limit),
                "recent": _pick(raw.get("recent") or [], fmt, limit, _min_recent_views())}

    try:
        if cached.exists() and time.time() - cached.stat().st_mtime < _cache_days() * 86400:
            raw = json.loads(cached.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return result(raw)
    except (OSError, ValueError):  # broken cache: search again
        pass

    if search is None:
        def search(q: str) -> list[dict]:
            return _youtube_search(q, socket_timeout=max(5.0, min(20.0, timeout / 2)))
    recent_url = "https://www.youtube.com/results?search_query=" + quote_plus(query) + "&sp=CAI%253D"

    def run() -> dict:
        return {"all_time": _safe(search, f"ytsearch{RESULTS}:{query}"),
                "recent": _safe(search, recent_url)}  # sorted by upload date

    pool = ThreadPoolExecutor(1)
    try:
        raw = pool.submit(run).result(timeout=timeout)
    except FuturesTimeout:
        logger.warning("clip-evaluator: searching %r took over %.0f s; carrying on without it", theme, timeout)
        return empty
    finally:
        pool.shutdown(wait=False)
    if raw["all_time"] or raw["recent"]:
        try:
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return result(raw)


def theme_of(topics: Optional[Iterable[str]] = None, summary: str = "", title: str = "", most: int = 2) -> str:
    """The general theme in a few words, from the topics the AI already found (or the video's title)."""
    parts = [t.strip() for t in (topics or []) if t and t.strip()][:most]
    if parts:
        return " ".join(parts)
    return (title or summary or "").strip()[:80]
