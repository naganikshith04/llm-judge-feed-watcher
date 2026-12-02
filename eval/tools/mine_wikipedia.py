"""One-off helper: list candidate text edits from Wikipedia for hand-labeling.

Not run in CI and not imported by tests. It prints candidate JSON lines with revision IDs and permalinks;
you label them by hand (label, reason, goal, category, split) before committing anything.

    python eval/tools/mine_wikipedia.py "Python (programming language)" --limit 5
"""
from __future__ import annotations

import argparse
import json
import sys

import httpx

API = "https://en.wikipedia.org/w/api.php"
UA = "llm-judge-feed-watcher-dataset-miner/0.1 (research script)"
MAX_CHARS = 1500


def fetch_revisions(title: str, limit: int) -> list[dict]:
    params = {
        "action": "query", "format": "json", "prop": "revisions", "titles": title,
        "rvlimit": str(limit + 1), "rvprop": "ids|comment|content", "rvslots": "main",
        "formatversion": "2",
    }
    resp = httpx.get(API, params=params, headers={"User-Agent": UA}, timeout=20)
    resp.raise_for_status()
    pages = resp.json()["query"]["pages"]
    return pages[0].get("revisions", [])


def candidates(title: str, limit: int) -> list[dict]:
    revs = fetch_revisions(title, limit)
    out = []
    for newer, older in zip(revs, revs[1:]):
        before = older["slots"]["main"]["content"][:MAX_CHARS]
        after = newer["slots"]["main"]["content"][:MAX_CHARS]
        if before == after:
            continue
        out.append({
            "id": f"wp-{older['revid']}-{newer['revid']}",
            "before": before,
            "after": after,
            "goal": "",
            "label": "",
            "reason": "",
            "category": "",
            "split": "",
            "source": {
                "type": "wikipedia",
                "title": title,
                "old_revid": older["revid"],
                "new_revid": newer["revid"],
                "permalink": f"https://en.wikipedia.org/w/index.php?title={title.replace(' ', '_')}&diff={newer['revid']}&oldid={older['revid']}",
                "edit_summary": newer.get("comment", ""),
            },
        })
    return out


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("title")
    p.add_argument("--limit", type=int, default=5)
    args = p.parse_args()
    for cand in candidates(args.title, args.limit):
        print(json.dumps(cand, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
