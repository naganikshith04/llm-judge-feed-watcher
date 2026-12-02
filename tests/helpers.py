from __future__ import annotations

import asyncio
import json
from pathlib import Path

from watcher.judge import JudgeResult, JudgeUnavailable, Verdict

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def run(coro):
    return asyncio.run(coro)


class FakeClock:
    def __init__(self, t: float = 1_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


class FakeJudge:
    model = "fake-model"
    prompt_version = "v1"

    def __init__(self, label="significant", confidence=0.9, reason="fake reason", invalid=False, unavailable=False):
        self.label, self.confidence, self.reason = label, confidence, reason
        self.invalid, self.unavailable = invalid, unavailable
        self.calls: list[tuple[str, str]] = []

    def judge(self, goal: str, diff: str) -> JudgeResult:
        self.calls.append((goal, diff))
        if self.unavailable:
            raise JudgeUnavailable("daemon down")
        if self.invalid:
            return JudgeResult(None, "not json", self.model, self.prompt_version, "invalid")
        v = Verdict(label=self.label, reason=self.reason, confidence=self.confidence)
        return JudgeResult(v, v.model_dump_json(), self.model, self.prompt_version)


class FakeOllamaClient:
    """Stands in for ollama.Client: scripted replies or exceptions, records every call."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls: list[dict] = []

    def chat(self, **kwargs):
        self.calls.append(kwargs)
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return {"message": {"content": item}}


def valid_json(label="significant", confidence=0.8, reason="ok") -> str:
    return json.dumps({"label": label, "reason": reason, "confidence": confidence})
