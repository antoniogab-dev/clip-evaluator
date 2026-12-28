# clip-evaluator

A repertoire of what makes a video clip work, for the AIs that pick and score clips in **SupoClip**,
**LongCut** and, later, **CutForge**.

It gives two text blocks to add to the prompts:

- `selection_block(fmt)`: rules drawn from retention research (Shorts and long videos) and real philosophy
  Shorts with hundreds of thousands to millions of views, each with its opening line and why it worked. It goes
  into the prompt that picks the moments.
- `ranking_block(fmt, theme)`: the same, plus the videos **on this video's theme** that worked on YouTube, both
  the most viewed of all time and the ones working right now. They are looked up on the spot and cached for 3
  days. It goes into the prompt that compares the candidates and gives the final score.

Formats: `short` (YouTube Shorts), `tiktok` (1.5 to 2 min) and `long` (10 to 20 min cuts).

```python
from clip_evaluator import selection_block, ranking_block, theme_of

pick_prompt = PICK_PROMPT + "\n\n" + selection_block("short")
score_prompt = SCORE_PROMPT + "\n\n" + ranking_block("short", theme_of(["medo", "coragem"]))
```

## Repertoire

The examples live in `clip_evaluator/data/repertoire.json`. Opening lines are kept in their original language
(Portuguese). To add the videos that worked on some themes:

```bash
python -m clip_evaluator.update "clóvis de barros" "cortella" --format short
```

It writes to `CLIP_EVALUATOR_DATA` when set, swaps the file in atomically and keeps edits made while it was searching. New items come with `"reviewed": false` and without the opening line and the reason: they stay out of the prompts until you fill in `why` and remove `"reviewed": false`, so text from YouTube never reaches the AI without a human look.

For the `short` format, half of the examples shown to the AI are clips of up to 50 seconds: sorted by views alone, the
one-to-three-minute hits would push them out. Each prompt shows up to 24 stored Shorts by default (`examples=` changes
it). The `tiktok` format (1.5 to 2 min) leaves out the examples of up to 60 seconds. Entries may carry `published` and
`measured_at`, the dates the video went up and its views were read.

## Edit style suggestion

`style_hint(fmt)` suggests the edit style the repertoire's hits use: the model (`ruptura` when most of their views
are in black-and-white videos, `limpo` otherwise) and the edit level (`subtle`, `bold` or `max`, from how often
they cut), weighted by views. The numbers come from the videos themselves:

```bash
python -m clip_evaluator.style --format short
```

For each reviewed example it downloads a small video-only copy (240p, or the smallest stream when there is no 240p; deleted right after), measures with ffmpeg the
share in black and white and the cuts per minute, and saves them next to the example. Needs `yt-dlp` and `ffmpeg`.
Add `--again` to measure everything again. An example without a `url` is found by a YouTube search only while `CLIP_EVALUATOR_SEARCH` is on. Only reviewed examples count, so marking one `"reviewed": false` or clearing its `why` takes it out of the suggestion too. A search result is used only when its title, channel and length match the entry (the channel must be the same name, a whole part of it such as `TV Cultura - Provoca`, or one of the entry's `channel_aliases`), and a measurement is not saved when the video's length is far from the entry's `seconds`. Each measurement keeps the `url` it came from: after you correct an entry's `url`, its old numbers stop counting and the next `style` run measures it again. `update` and `style` hold an operating-system lock on `repertoire.json.lock` while they write, so they never overwrite each other (a crashed command releases it); close the file in your editor while they run. If `CLIP_EVALUATOR_DATA` is a symlink, the real file is the one read, locked and replaced. Older copies replace the symlink itself with a regular file, so if you ever go back to one, point its `CLIP_EVALUATOR_DATA` at the real file first (and if the link was already replaced, merge the two copies before linking again). A replaced file keeps the old one's permissions, and `style` leaves the file untouched when it measured nothing. Older copies of `update` do not take the lock: keep them stopped whenever a current `update` or `style` may run, not only before the first `style` run.

## Settings

| Variable | Default | What it does |
| --- | --- | --- |
| `CLIP_EVALUATOR_SEARCH` | `on` | `off` turns off the live search (only the stored repertoire is used) |
| `CLIP_EVALUATOR_NICHE` | the repertoire's `niche` (`filosofia`) | word added to every search to keep it on the channel's subject |
| `CLIP_EVALUATOR_MIN_RECENT_VIEWS` | `1000` | views a recent video needs to count as working |
| `CLIP_EVALUATOR_CACHE` | `~/.cache/clip-evaluator` | where searches are cached |
| `CLIP_EVALUATOR_CACHE_DAYS` | `3` | how long a search is reused |
| `CLIP_EVALUATOR_DATA` | the package's JSON | another repertoire file |

The search uses `yt-dlp` only to read the result list; it downloads no video. Without internet, or when YouTube
blocks it, the evaluator carries on with the stored repertoire.

## Using it from another project

Install it (`pip install -e path/to/clip-evaluator[search]`), or put the repository folder on `sys.path`
(SupoClip and LongCut mount it at `/opt/clip-evaluator` and look there).

## Tests

```bash
pip install -e .[dev]
pytest
```
