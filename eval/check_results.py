"""Fail if eval/RESULTS.md lists a model with no matching results JSON (used in CI)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

from .report import HEADER_RE, RESULTS_DIR, RESULTS_MD, load_results


def check(md_path: Path = RESULTS_MD, results_dir: Path = RESULTS_DIR) -> list[str]:
    if not md_path.exists():
        return [f"{md_path.name} is missing"]
    text = md_path.read_text(encoding="utf-8")
    have = {(r["model"], r["prompt_version"]): r["_file"] for r in load_results(results_dir)}
    problems = []
    listed = set()
    for model, pv in HEADER_RE.findall(text):
        listed.add((model, pv))
        if (model, pv) not in have:
            problems.append(f"RESULTS.md lists {model} (prompt {pv}) but no matching results JSON exists")
    for ref in re.findall(r"\]\(results/([^)]+)\)", text):
        if not (results_dir / ref).exists():
            problems.append(f"RESULTS.md links to missing file results/{ref}")
    for key in have:
        if key not in listed:
            problems.append(f"results JSON for {key[0]} (prompt {key[1]}) is not listed in RESULTS.md")
    return problems


def main() -> int:
    problems = check()
    if problems:
        print("\n".join(problems))
        return 1
    print("RESULTS.md is consistent with eval/results/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
