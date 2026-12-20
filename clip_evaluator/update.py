"""Adds to the stored repertoire the videos that worked on the given themes.

    python -m clip_evaluator.update "clóvis de barros" "cortella" "karnal" --format short

Searches each theme on YouTube (all time and recent) and merges the results into the repertoire file
(CLIP_EVALUATOR_DATA, else the package's data/repertoire.json) without duplicates. New items come with
"reviewed": false and without "opening" and "why": they stay out of the prompts until someone fills those in and
removes "reviewed": false, so text from YouTube never reaches the AI without a human look.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

from .repertoire import data_path, locked
from .search import theme_examples


def _read(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SystemExit(f"{path} is not a JSON object; fix it before updating")
    return data


def _write_atomic(path: Path, data: dict) -> None:
    """Writes a complete file next to the target, then swaps it in; the old file stays intact on failure.

    The new file keeps the old one's permission bits, so readers under other accounts keep reading it."""
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        if path.exists():
            shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("themes", nargs="+", help="themes or names to search for")
    parser.add_argument("--format", dest="fmt", choices=("short", "tiktok", "long"), default="short")
    parser.add_argument("--limit", type=int, default=6, help="videos per list (default 6)")
    args = parser.parse_args(argv)

    path = data_path()
    _read(path)  # fail early on a broken file, before searching
    os.environ["CLIP_EVALUATOR_CACHE_DAYS"] = "0"  # always search again
    found_items: list[tuple[str, dict]] = []
    for theme in args.themes:
        found = theme_examples(theme, args.fmt, limit=args.limit, timeout=120)
        found_items += [(theme, item) for item in found["all_time"] + found["recent"]]
        print(f"{theme}: {len(found['all_time'])} all-time, {len(found['recent'])} recent")

    # Read the file again right before writing, under the shared lock, so edits made while the search ran and
    # other commands writing the repertoire are kept.
    with locked(path):
        data = _read(path)
        items = data.setdefault("long" if args.fmt == "long" else "shorts", [])
        known = {(i.get("title") or "").lower() for i in items if isinstance(i, dict)}
        added = 0
        for theme, item in found_items:
            if item["title"].lower() in known:
                continue
            known.add(item["title"].lower())
            items.append({"title": item["title"], "channel": item["channel"], "views": item["views"],
                          "seconds": item["seconds"], "theme": theme, "opening": "", "why": "", "reviewed": False})
            added += 1
        data["updated_at"] = time.strftime("%Y-%m-%d")
        _write_atomic(path, data)
    print(f"{added} new videos in {path} (marked \"reviewed\": false until you fill in why they work)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
