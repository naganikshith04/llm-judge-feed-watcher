"""asyncio scheduler loop started from the FastAPI lifespan (no apscheduler)."""
from __future__ import annotations

import asyncio
import logging

from .pipeline import Pipeline

log = logging.getLogger("watcher.scheduler")


class Scheduler:
    def __init__(self, pipeline: Pipeline, tick_s: float) -> None:
        self.pipeline = pipeline
        self.tick_s = tick_s
        self._stop = asyncio.Event()

    def stop(self) -> None:
        self._stop.set()

    async def run(self) -> None:
        while not self._stop.is_set():
            try:
                await self.pipeline.tick()
            except Exception:
                log.exception("scheduler tick failed")
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.tick_s)
            except asyncio.TimeoutError:
                pass
