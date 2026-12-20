"""Daemon loop: drain collectors, evaluate health and stress, render on schedule."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from lore.clock import Clock
from lore.collect.base import Batch, Collector
from lore.collect.stress_sources import SourceReading
from lore.config import Config
from lore.model.neglect import sample_from_signals
from lore.model.stress import (
    HealEvent,
    KeyState,
    OpenEvent,
    UpdateSeverity,
    step,
)
from lore.render.kintsugi import generate_geometry
from lore.rng import derive

logger = logging.getLogger(__name__)

FLUSH_SECONDS = 60.0
HEALTH_SECONDS = 3600.0
SLEEP_STEP = 1.0
SLEEP_MAX = 5.0


@dataclass
class TickReport:
    """What one daemon tick did."""

    paused: bool = False
    flushed: bool = False
    neglect: float | None = None
    opened: int = 0
    updated: int = 0
    healed: int = 0
    rendered: bool = False
    drained: dict[str, float] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


class Daemon:
    """The collection and rendering scheduler. tick() never sleeps."""

    def __init__(
        self,
        cfg: Config,
        repo: Any,
        collectors: list[Collector],
        stress_sources: Callable[[], dict[str, SourceReading]],
        clock: Clock,
        renderer: Callable[[], Path | None],
        setter: Callable[[Path], Any] | None = None,
        health: Any | None = None,
    ) -> None:
        self.cfg = cfg
        self.repo = repo
        self.collectors = list(collectors)
        self.stress_sources = stress_sources
        self.clock = clock
        self.renderer = renderer
        self.setter = setter
        self.health = health
        self.key_states: dict[str, KeyState] = {}
        self._last_flush = -1e18
        self._last_health = -1e18
        self._last_stress = -1e18
        self._last_render = -1e18
        self._stop = False

    def stop(self) -> None:
        """Ask run_forever to exit after the current tick."""
        self._stop = True

    def _base_seed(self) -> int:
        if self.cfg.render.seed:
            return int(self.cfg.render.seed)
        stored = self.repo.get_meta("install_id")
        if stored:
            try:
                return int(stored)
            except ValueError:
                return 7
        return 7

    def _flush(self, report: TickReport) -> None:
        day = self.clock.today()
        for collector in self.collectors:
            try:
                batch: Batch = collector.drain()
            except Exception as exc:
                logger.exception("collector %s failed to drain", collector.name)
                report.errors.append(f"{collector.name}: {exc}")
                continue
            if batch.traffic is not None:
                self.repo.add_to_day_grid(day, "traffic", batch.traffic)
            if batch.dwell is not None:
                self.repo.add_to_day_grid(day, "dwell", batch.dwell)
            if batch.clicks is not None:
                self.repo.add_to_day_grid(day, "clicks", batch.clicks)
            for category, seconds in batch.app_seconds.items():
                if seconds > 0.0:
                    self.repo.add_app_seconds(day, category, seconds)
            if batch.active_seconds > 0.0:
                self.repo.add_active_seconds(day, batch.active_seconds)
            report.drained[collector.name] = float(batch.active_seconds)
        report.flushed = True

    def _health_step(self, report: TickReport, now: float) -> None:
        if self.health is None:
            return
        signals = self.health.poll(now)
        previous = self.repo.latest_neglect_index(0.0)
        elapsed = ((now - self._last_health) / 86400.0) if self._last_health > 0 else 1.0 / 24.0
        sample = sample_from_signals(signals, int(now), previous, elapsed)
        self.repo.add_neglect_sample(sample)
        report.neglect = sample.index_value

    def _stress_step(self, report: TickReport, now: float) -> bool:
        readings = self.stress_sources() or {}
        render_due = False
        base_seed = self._base_seed()
        for key, reading in readings.items():
            state = self.key_states.get(key, KeyState(key=key))
            new_state, action = step(state, float(reading.severity), self.cfg.stress)
            if isinstance(action, OpenEvent):
                event_id = self.repo.next_stress_id()
                event_seed = int(derive(base_seed, "event", key, event_id).integers(1, 2**62))
                geometry = generate_geometry(event_seed, event_id, action.severity)
                opened_id = self.repo.open_event(
                    key, reading.kind, action.severity, event_seed, geometry
                )
                new_state = replace(
                    new_state, open_event_id=opened_id, max_severity=action.severity
                )
                report.opened += 1
                render_due = True
            elif isinstance(action, UpdateSeverity):
                open_id = state.open_event_id
                if open_id is not None and open_id != -1:
                    self.repo.update_event_severity(open_id, action.severity)
                    report.updated += 1
            elif isinstance(action, HealEvent) and state.open_event_id not in (None, -1):
                open_id = int(state.open_event_id or 0)
                self.repo.heal_event(open_id, int(now))
                report.healed += 1
                render_due = True
            self.key_states[key] = new_state
        return render_due

    def tick(self) -> TickReport:
        """Run one deterministic iteration without sleeping."""
        report = TickReport()
        now = float(self.clock.now())
        if self.repo.get_meta("paused") == "1":
            report.paused = True
            return report

        if now - self._last_flush >= FLUSH_SECONDS or self._last_flush < 0:
            try:
                self._flush(report)
            except Exception as exc:
                logger.exception("flush step failed")
                report.errors.append(f"flush: {exc}")
            self._last_flush = now

        if now - self._last_health >= HEALTH_SECONDS or self._last_health < 0:
            try:
                self._health_step(report, now)
            except Exception as exc:
                logger.exception("health step failed")
                report.errors.append(f"health: {exc}")
            self._last_health = now

        render_due = False
        poll_seconds = float(self.cfg.stress.poll_minutes) * 60.0
        if now - self._last_stress >= poll_seconds or self._last_stress < 0:
            try:
                render_due = self._stress_step(report, now)
            except Exception as exc:
                logger.exception("stress step failed")
                report.errors.append(f"stress: {exc}")
            self._last_stress = now

        interval = float(self.cfg.render.interval_minutes) * 60.0
        if render_due or now - self._last_render >= interval or self._last_render < 0:
            try:
                result = self.renderer()
                if (
                    result is not None
                    and self.cfg.render.apply_wallpaper
                    and self.setter is not None
                ):
                    self.setter(result)
                report.rendered = True
            except Exception as exc:
                logger.exception("render step failed")
                report.errors.append(f"render: {exc}")
            self._last_render = now
        return report

    def flush_pending(self) -> None:
        """Flush collector buffers (used on shutdown)."""
        try:
            self._flush(TickReport())
        except Exception:
            logger.debug("final flush failed", exc_info=True)

    def run_forever(self, sleep: Callable[[float], None] = time.sleep) -> None:
        """Run tick() until stop() is called or an interrupt arrives."""
        self._stop = False
        try:
            while not self._stop:
                try:
                    self.tick()
                except Exception:
                    logger.exception("daemon tick crashed")
                waited = 0.0
                while waited < SLEEP_MAX and not self._stop:
                    sleep(SLEEP_STEP)
                    waited += SLEEP_STEP
        finally:
            self.flush_pending()

    def next_render_due(self) -> float:
        """Epoch seconds when the next scheduled render happens."""
        return float(self._last_render) + float(self.cfg.render.interval_minutes) * 60.0
