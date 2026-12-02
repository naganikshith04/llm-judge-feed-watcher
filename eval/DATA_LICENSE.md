# Data license and provenance

## What is in `data/diffs.jsonl`

All 50 records currently have `source.type = "author_snapshot"`: before/after text pairs written by the
project author in the style of changelog and page snapshots. They are **not** mined from Wikipedia and
nothing in the file claims a revision ID. v1 of the dataset is therefore small and synthetic in origin;
read any score on it as indicative only.

## Labels

Labels (`significant` / `noise`), reasons and categories are the author's own judgment for the stated goal.
Another person could reasonably disagree on some rows (for example `d033`, `d047`).

## Wikipedia material (CC BY-SA)

`tools/mine_wikipedia.py` can fetch real revision pairs through the MediaWiki API for hand-labeling. Any
record built from it must use `source.type = "wikipedia"` with `old_revid`, `new_revid` and a `permalink`
(enforced by `python -m eval.schema`). Wikipedia text is licensed CC BY-SA 4.0
(https://creativecommons.org/licenses/by-sa/4.0/); attribute the article, list its authors via the
permalink history, and release derived records under the same license. Author-written records and the
rest of this repository are covered by the MIT license in the repository root.
