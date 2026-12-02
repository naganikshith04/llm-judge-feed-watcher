import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_docs  # noqa: E402


def test_readme_commands_and_links_resolve():
    assert check_docs.check(ROOT) == []


def test_readme_has_required_sections_and_honesty_markers():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for section in ("## What it does", "## Quickstart", "## Architecture", "## Beyond the original", "## Evaluation", "## Limitations"):
        assert section in text
    assert "Built with AI assistance." in text
    assert "no auth" in text.lower() and "robots.txt" in text


def test_docs_check_detects_a_bad_command(tmp_path):
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "package.json").write_text('{"scripts": {"dev": "x"}}')
    (tmp_path / "Makefile").write_text("test:\n\techo hi\n")
    (tmp_path / "README.md").write_text("```bash\nmake nonsense\nnpm run missing\npython -m nothing.here\n```\n[x](nope.md)\n")
    assert len(check_docs.check(tmp_path)) == 4


def test_requirements_are_fully_pinned():
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        if line.strip():
            assert re.fullmatch(r"[A-Za-z0-9_.\-]+==\d[\w.]*", line.strip()), line


def test_env_example_lists_every_environment_variable():
    used = set()
    for path in (ROOT / "backend" / "watcher").glob("*.py"):
        used |= set(re.findall(r'"((?:WATCHER_|OLLAMA_)[A-Z_]+)"', path.read_text(encoding="utf-8")))
    example = (ROOT / ".env.example").read_text()
    for var in used:
        assert var + "=" in example, var


def test_web_package_pins_exact_versions_and_has_test_script():
    pkg = json.loads((ROOT / "web" / "package.json").read_text())
    for group in ("dependencies", "devDependencies"):
        for name, version in pkg[group].items():
            assert re.fullmatch(r"\d+\.\d+\.\d+", version), (name, version)
    assert pkg["dependencies"]["next"] == "16.5.0"
    assert "node" in pkg["scripts"]["test"] and "tsc" in pkg["scripts"]["typecheck"]


def test_dashboard_routes_and_states_exist():
    app = ROOT / "web" / "app"
    for route in ("page.tsx", "changes/page.tsx", "changes/[id]/page.tsx", "rules/page.tsx", "eval/page.tsx"):
        src = (app / route).read_text(encoding="utf-8")
        # ChangesTable renders its own empty, loading and error states
        assert ("ErrorState" in src and "Empty" in src) or "ChangesTable" in src, route


def test_no_external_assets_or_html_injection_in_dashboard():
    for path in list((ROOT / "web" / "app").rglob("*.*")) + list((ROOT / "web" / "components").rglob("*.*")):
        text = path.read_text(encoding="utf-8")
        assert "dangerouslySetInnerHTML" not in text, path
        assert not re.search(r"(src|href)=[\"']https?://", text), path
        assert "@import" not in text and "fonts.googleapis" not in text, path


def _lum(hex_color: str) -> float:
    rgb = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _ratio(a: str, b: str) -> float:
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_palette_contrast_meets_targets():
    css = (ROOT / "web" / "app" / "globals.css").read_text(encoding="utf-8")
    var = lambda n: re.search(rf"--{n}:\s*(#[0-9A-Fa-f]{{6}})", css).group(1)  # noqa: E731
    assert _ratio(var("ink"), var("bg")) >= 4.5
    assert _ratio(var("muted"), var("bg")) >= 4.5
    assert _ratio(var("ink-soft"), var("surface")) >= 4.5
