from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping

USER_AGENT = "llm-judge-feed-watcher/0.1 (self-hosted feed monitor)"
ROBOTS_TOKEN = "llm-judge-feed-watcher"


def _int(env: Mapping[str, str], key: str, default: int) -> int:
    raw = env.get(key)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{key} must be an integer, got {raw!r}") from exc


def _float(env: Mapping[str, str], key: str, default: float) -> float:
    raw = env.get(key)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"{key} must be a number, got {raw!r}") from exc


def _bool(env: Mapping[str, str], key: str, default: bool) -> bool:
    raw = env.get(key)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


@dataclass(frozen=True)
class Settings:
    db_path: str = "watcher.db"
    ollama_host: str = "http://127.0.0.1:11434"
    model: str = "llama3.1:8b"
    min_host_interval_s: int = 900
    max_response_bytes: int = 2 * 1024 * 1024
    max_redirects: int = 5
    fetch_timeout_s: float = 15.0
    ssrf_allowlist: tuple[str, ...] = ()
    dashboard_origin: str = "http://localhost:3000"
    retention_days: int = 30
    tick_s: int = 30
    scheduler_enabled: bool = True
    concurrency: int = 2
    webhook_secret: str = ""
    eval_results_dir: str = ""
    user_agent: str = USER_AGENT

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        allow = tuple(
            h.strip().lower() for h in env.get("WATCHER_SSRF_ALLOWLIST", "").split(",") if h.strip()
        )
        d = cls()
        return cls(
            db_path=env.get("WATCHER_DB_PATH") or d.db_path,
            ollama_host=env.get("OLLAMA_HOST") or d.ollama_host,
            model=env.get("WATCHER_MODEL") or d.model,
            min_host_interval_s=_int(env, "WATCHER_MIN_HOST_INTERVAL_S", d.min_host_interval_s),
            max_response_bytes=_int(env, "WATCHER_MAX_RESPONSE_BYTES", d.max_response_bytes),
            max_redirects=_int(env, "WATCHER_MAX_REDIRECTS", d.max_redirects),
            fetch_timeout_s=_float(env, "WATCHER_FETCH_TIMEOUT_S", d.fetch_timeout_s),
            ssrf_allowlist=allow,
            dashboard_origin=env.get("WATCHER_DASHBOARD_ORIGIN") or d.dashboard_origin,
            retention_days=_int(env, "WATCHER_RETENTION_DAYS", d.retention_days),
            tick_s=_int(env, "WATCHER_TICK_S", d.tick_s),
            scheduler_enabled=_bool(env, "WATCHER_SCHEDULER", d.scheduler_enabled),
            concurrency=max(1, _int(env, "WATCHER_CONCURRENCY", d.concurrency)),
            webhook_secret=env.get("WATCHER_WEBHOOK_SECRET", ""),
            eval_results_dir=env.get("WATCHER_EVAL_RESULTS_DIR", ""),
        )
