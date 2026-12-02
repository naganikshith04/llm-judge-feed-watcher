"""Docs check: README commands exist in the Makefile / package scripts / source tree, and relative links resolve."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL_MODULES = {"pytest", "uvicorn", "pip"}


def check(root: Path = ROOT) -> list[str]:
    readme = (root / "README.md").read_text(encoding="utf-8")
    problems: list[str] = []

    makefile = (root / "Makefile").read_text(encoding="utf-8")
    targets = set(re.findall(r"^([A-Za-z0-9_.-]+):", makefile, re.M))
    scripts = set(json.loads((root / "web" / "package.json").read_text(encoding="utf-8"))["scripts"])

    for block in re.findall(r"```[a-z]*\n(.*?)```", readme, re.S):
        for raw in block.splitlines():
            line = raw.strip()
            m = re.match(r"make\s+([\w.-]+)", line)
            if m and m.group(1) not in targets:
                problems.append(f"README uses `make {m.group(1)}` but the Makefile has no such target")
            m = re.match(r"npm run\s+([\w:.-]+)", line)
            if m and m.group(1) not in scripts:
                problems.append(f"README uses `npm run {m.group(1)}` but web/package.json has no such script")
            m = re.match(r"python -m\s+([\w.]+)", line)
            if m:
                mod = m.group(1)
                if mod.split(".")[0] in EXTERNAL_MODULES:
                    continue
                rel = Path(*mod.split("."))
                candidates = [root / rel.with_suffix(".py"), root / "backend" / rel.with_suffix(".py")]
                if not any(c.exists() for c in candidates):
                    problems.append(f"README runs `python -m {mod}` but no such module exists")

    for target in re.findall(r"\]\(([^)\s]+)\)", readme):
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        path = target.split("#")[0]
        if path and not (root / path).exists():
            problems.append(f"README link {target} does not resolve")
    return problems


def main() -> int:
    problems = check()
    if problems:
        print("\n".join(problems))
        return 1
    print("docs check ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
