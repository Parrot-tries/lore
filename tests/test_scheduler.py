"""Daemon scheduler with fake collectors, stress sources, health and renderer."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from lore.clock import FakeClock
from lore.collect.base import Batch
from lore.collect.stress_sources import SourceReading
from lore.config import Config, PrivacyConfig, RenderConfig, StressConfig
from lore.model.grids import GRID_H, GRID_W
from lore.model.neglect import NeglectSignals
from lore.store.repo import Repository

START = 1_700_000_000.0
STEP = 300.0


class FakeCollector:
    name = "fake"

    def __init__(self) -> None:
        self.drains = 0
        self.pending: list[Batch] = []

    def available(self) -> tuple[bool, str]:
        return True, ""

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def drain(self) -> Batch:
        self.drains += 1
        return self.pending.pop(0) if self.pending else Batch()


class FakeHealth:
    def __init__(self) -> None:
        self.calls = 0

    def poll(self, now: float | None = None) -> NeglectSignals:
        self.calls += 1
        return NeglectSignals(
            uptime_days=0.2,
            downloads_old_files=1,
            desktop_files=1,
            trash_mb=5.0,
            disk_used_fraction=0.5,
            days_since_tidy=0.5,
        )


class BadCollector(FakeCollector):
    name = "bad"

    def drain(self) -> Batch:
        raise RuntimeError("collector exploded")


def _batch() -> Batch:
    traffic = np.zeros((GRID_H, GRID_W), dtype=np.uint32)
    traffic[0, 0] = 1
    return Batch(traffic=traffic, app_seconds={"code": 10.0}, active_seconds=STEP)


def _config() -> Config:
    return Config(
        privacy=PrivacyConfig(consent=True),
        render=RenderConfig(interval_minutes=60, apply_wallpaper=True),
        stress=StressConfig(poll_minutes=5, confirm_polls=2),
    )


def _daemon(repo, clock, collector, readings, cfg=None):
    from lore.collect.scheduler import Daemon

    renders: list[Path] = []
    applied: list[Path] = []
    health = FakeHealth()

    def renderer() -> Path:
        renders.append(Path("wall.png"))
        return Path("wall.png")

    def setter(path: Path) -> None:
        applied.append(path)

    daemon = Daemon(
        cfg or _config(),
        repo,
        [collector],
        lambda: {key: SourceReading("disk", sev) for key, sev in readings.items()},
        clock,
        renderer,
        setter,
        health=health,
    )
    return daemon, renders, applied, health


def test_three_day_simulation(tmp_path: Path) -> None:
    clock = FakeClock(START)
    repo = Repository(tmp_path / "d.sqlite", clock=clock)
    try:
        collector = FakeCollector()
        readings = {"disk": 0.9}
        daemon, renders, applied, health = _daemon(repo, clock, collector, readings)
        opened = healed = 0
        render_ticks = 0
        for i in range(3 * 288):
            if i == 6:
                readings["disk"] = 0.05
            if i == 30:
                readings["disk"] = 0.9
            collector.pending.append(_batch())
            report = daemon.tick()
            opened += report.opened
            healed += report.healed
            render_ticks += int(report.rendered)
            assert not report.errors, report.errors
            clock.advance(STEP)
        assert opened == 2
        assert healed == 1
        events = repo.all_events()
        assert len(events) == 2
        assert events[0].healed_at is not None
        assert events[1].healed_at is None
        assert events[0].geometry["branches"]
        assert 72 <= render_ticks <= 85
        assert len(renders) == render_ticks
        assert len(applied) == render_ticks
        assert repo.total_active_seconds() == 3 * 86400.0
        assert collector.drains >= 3 * 144
        assert health.calls >= 72
        stats = repo.stats()
        assert stats.counts["neglect_samples"] >= 72
        assert 3 <= stats.counts["day_apps"] <= 4
        apps = repo.get_app_seconds("2023-11-14", "2023-11-29")
        assert len(apps) in (3, 4)
        assert sum(day["code"] for day in apps.values()) == 864 * 10.0
    finally:
        repo.close()


def test_paused_daemon_does_nothing(tmp_path: Path) -> None:
    clock = FakeClock(START)
    repo = Repository(tmp_path / "p.sqlite", clock=clock)
    try:
        repo.set_meta("paused", "1")
        collector = FakeCollector()
        daemon, renders, applied, health = _daemon(repo, clock, collector, {"disk": 0.0})
        report = daemon.tick()
        assert report.paused is True
        assert report.rendered is False
        assert collector.drains == 0
        assert health.calls == 0
        assert renders == [] and applied == []
        repo.set_meta("paused", "0")
        report2 = daemon.tick()
        assert report2.paused is False
        assert report2.rendered is True
    finally:
        repo.close()


def test_failing_collector_reports_error_and_continues(tmp_path: Path) -> None:
    clock = FakeClock(START)
    repo = Repository(tmp_path / "e.sqlite", clock=clock)
    try:
        collector = BadCollector()
        daemon, renders, _, _ = _daemon(repo, clock, collector, {"disk": 0.0})
        report = daemon.tick()
        assert any("bad" in err for err in report.errors)
        assert report.rendered is True
        assert len(renders) == 1
    finally:
        repo.close()


def test_apply_wallpaper_false_skips_setter(tmp_path: Path) -> None:
    clock = FakeClock(START)
    repo = Repository(tmp_path / "s.sqlite", clock=clock)
    try:
        cfg = Config(
            privacy=PrivacyConfig(consent=True),
            render=RenderConfig(interval_minutes=60, apply_wallpaper=False),
        )
        collector = FakeCollector()
        daemon, renders, applied, _ = _daemon(repo, clock, collector, {"disk": 0.0}, cfg)
        report = daemon.tick()
        assert report.rendered is True
        assert renders and applied == []
    finally:
        repo.close()


def test_run_forever_flushes_on_stop(tmp_path: Path) -> None:
    clock = FakeClock(START)
    repo = Repository(tmp_path / "r.sqlite", clock=clock)
    try:
        collector = FakeCollector()
        collector.pending.append(_batch())
        daemon, _, _, _ = _daemon(repo, clock, collector, {"disk": 0.0})
        sleeps = 0

        def fake_sleep(_seconds: float) -> None:
            nonlocal sleeps
            sleeps += 1
            clock.advance(1.0)
            if sleeps >= 2:
                daemon.stop()

        daemon.run_forever(sleep=fake_sleep)
        assert sleeps == 2
        assert repo.total_active_seconds() == STEP
        assert daemon.next_render_due() > START
        assert collector.drains >= 2  # tick flush + final flush
    finally:
        repo.close()
