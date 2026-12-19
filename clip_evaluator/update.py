"""Adds to the stored repertoire the videos that worked on the given themes.

    python -m clip_evaluator.update "clóvis de barros" "cortella" "karnal" --format short

Searches each theme on YouTube (all time and recent), merges the results into data/repertoire.json without
duplicates, and saves it. New items come without "opening" and "why": fill those in by hand for the best ones.
"""

from __future__ import annotations

import argparse
import json
import os
import time

from .repertoire import DATA_FILE
from .search import theme_examples


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("themes", nargs="+", help="themes or names to search for")
    parser.add_argument("--format", dest="fmt", choices=("short", "tiktok", "long"), default="short")
    parser.add_argument("--limit", type=int, default=6, help="videos per list (default 6)")
    args = parser.parse_args(argv)

    os.environ["CLIP_EVALUATOR_CACHE_DAYS"] = "0"  # always search again
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    items = data.setdefault("long" if args.fmt == "long" else "shorts", [])
    known = {(i.get("title") or "").lower() for i in items}
    added = 0
    for theme in args.themes:
        found = theme_examples(theme, args.fmt, limit=args.limit, timeout=120)
        for item in found["all_time"] + found["recent"]:
            if item["title"].lower() in known:
                continue
            known.add(item["title"].lower())
            items.append({"title": item["title"], "channel": item["channel"], "views": item["views"],
                          "seconds": item["seconds"], "theme": theme, "opening": "", "why": ""})
            added += 1
        print(f"{theme}: {len(found['all_time'])} all-time, {len(found['recent'])} recent")
    data["updated_at"] = time.strftime("%Y-%m-%d")
    DATA_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{added} new videos in {DATA_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
