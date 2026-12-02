import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "backend", ROOT, Path(__file__).resolve().parent):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import pytest  # noqa: E402

from watcher import netguard  # noqa: E402


@pytest.fixture
def resolver(monkeypatch):
    """Fake DNS: every name resolves to a public address unless the test maps it elsewhere."""
    table: dict[str, list[str]] = {}

    def fake(host: str) -> list[str]:
        return table.get(host, ["93.184.216.34"])

    monkeypatch.setattr(netguard, "resolve_host", fake)
    return table
