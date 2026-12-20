"""Fake-input tests for collectors: mouse accumulator, window categories, health, stress."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pytest

from lore.clock import FakeClock
from lore.collect.base import ActivityGate, Batch
from lore.collect.health import HealthCollector
from lore.collect.mouse import MouseAccumulator, MouseCollector
from lore.collect.stress_sources import (
    SourceReading,
    collect_stress,
    custom_severity,
    disk_reading,
    git_dirty_severity,
    git_key,
)
from lore.collect.window import DAILY_CAP_SECONDS, WindowCollector
from lore.config import CustomStress, StressConfig
from lore.model.categories import CATEGORIES, categorize
from lore.model.grids import GRID_H, GRID_W
from lore.model.neglect import NeglectSignals
from lore.store.repo import Repository


# ------------------------------------------------------------------ categories
def test_categorize_known_names_and_paths() -> None:
    assert categorize("firefox") == "browser"
    assert categorize("Firefox.EXE") == "browser"
    assert categorize("/usr/bin/firefox") == "browser"
    assert categorize("Code.exe") == "code"
    assert categorize("code-insiders") == "code"
    assert categorize("totally-unknown-app-xyz") == "other"
    assert categorize("") == "other"
    assert categorize("   ") == "other"
    for name in ("firefox", "code", "steam", "slack", "blender", "excel", "explorer"):
        assert categorize(name) in CATEGORIES


# ----------------------------------------------------------------------- batch
def test_batch_merge_accumulates() -> None:
    traffic = np.zeros((GRID_H, GRID_W), dtype=np.uint32)
    traffic[0, 0] = 2
    first = Batch(traffic=traffic, app_seconds={"code": 5.0}, active_seconds=1.5)
    second = Batch(
        traffic=traffic,
        dwell=traffic.copy(),
        clicks=traffic.copy(),
        app_seconds={"code": 2.5, "browser": 1.0},
        active_seconds=0.5,
    )
    first.merge(second)
    assert first.traffic is not None
    assert int(first.traffic[0, 0]) == 4
    assert first.traffic.dtype == np.uint32
    assert first.dwell is not None and first.clicks is not None
    assert first.app_seconds == {"code": 7.5, "browser": 1.0}
    assert first.active_seconds == 2.0
    first.merge(Batch(app_seconds={"games": 3.0}))
    assert first.dwell is not None and int(first.dwell[0, 0]) == 2
    assert first.app_seconds["games"] == 3.0


# ------------------------------------------------------------------------ gate
def test_activity_gate() -> None:
    gate = ActivityGate()
    assert gate.is_active(100.0, 60.0) is False
    gate.touch(100.0)
    assert gate.is_active(100.0, 60.0) is True
    assert gate.is_active(160.0, 60.0) is True
    assert gate.is_active(160.1, 60.0) is False


# ----------------------------------------------------------- mouse accumulator
def _acc(**kwargs) -> MouseAccumulator:
    defaults = {"idle_seconds": 60.0, "screen_size": (1000, 500)}
    defaults.update(kwargs)
    return MouseAccumulator(**defaults)


def test_mouse_first_sample_stamps_nothing() -> None:
    acc = _acc()
    acc.handle_move(500, 250, t=0.0)
    batch = acc.drain()
    assert batch.traffic is not None and int(batch.traffic.sum()) == 0
    assert batch.active_seconds == 0.0


def test_mouse_segment_sets_traffic_and_active_seconds() -> None:
    acc = _acc()
    acc.handle_move(500, 250, t=0.0)
    acc.handle_move(600, 260, t=0.1)
    batch = acc.drain()
    assert batch.traffic is not None
    assert int(batch.traffic.sum()) > 0
    assert batch.traffic.shape == (GRID_H, GRID_W)
    assert batch.active_seconds == pytest.approx(0.1, abs=1e-6)
    assert int(batch.traffic[70:76, 125:155].sum()) > 0
    after = acc.drain()
    assert after.traffic is not None and int(after.traffic.sum()) == 0
    assert after.active_seconds == 0.0


def test_mouse_coalesces_fast_samples() -> None:
    acc = _acc()
    acc.handle_move(500, 250, t=0.0)
    acc.handle_move(900, 400, t=0.02)  # within 50 ms: coalesced, ignored
    assert acc.prev_pos == pytest.approx((0.5, 0.5))
    acc.handle_move(600, 260, t=0.10)
    batch = acc.drain()
    assert batch.active_seconds == pytest.approx(0.10, abs=1e-6)
    assert acc.prev_pos == pytest.approx((0.6, 0.52))
    assert batch.traffic is not None
    assert int(batch.traffic[70:76, 125:160].sum()) > 0
    assert int(batch.traffic[100:115, 220:235].sum()) == 0


def test_mouse_active_seconds_cap() -> None:
    acc = _acc(idle_seconds=60.0)
    acc.handle_move(100, 100, t=0.0)
    acc.handle_move(120, 100, t=1.5)
    acc.handle_move(500, 300, t=4.5)  # dt = 3 s: traffic yes, active no
    batch = acc.drain()
    assert batch.active_seconds == pytest.approx(1.5)
    assert batch.traffic is not None and int(batch.traffic.sum()) > 0


def test_mouse_gap_above_idle_resets() -> None:
    acc = _acc(idle_seconds=60.0)
    acc.handle_move(100, 100, t=0.0)
    acc.handle_move(120, 100, t=0.1)
    acc.drain()
    acc.handle_move(300, 300, t=500.0)  # gap > idle: reset, no stamp
    acc.handle_move(320, 300, t=500.1)
    batch = acc.drain()
    assert batch.active_seconds == pytest.approx(0.1)
    assert batch.traffic is not None


def test_mouse_clicks_only_on_press() -> None:
    acc = _acc()
    acc.handle_click(100, 100, t=1.0, pressed=True)
    acc.handle_click(100, 100, t=1.1, pressed=False)
    batch = acc.drain()
    assert batch.clicks is not None
    assert int(batch.clicks.sum()) == 1
    assert batch.clicks.shape == (GRID_H, GRID_W)
    assert int(batch.clicks[GRID_H // 5, GRID_W // 10]) >= 1


def test_mouse_dwell_after_stillness_threshold() -> None:
    acc = _acc()
    acc.handle_move(500, 250, t=0.0)
    for i in range(1, 61):
        acc.handle_move(500.0 + (i % 2) * 0.001, 250.0, t=i * 0.1)
    batch = acc.drain()
    assert batch.dwell is not None
    assert int(batch.dwell.sum()) > 0
    assert batch.active_seconds > 0.0


def test_mouse_short_stillness_does_not_dwell() -> None:
    acc = _acc()
    acc.handle_move(500, 250, t=0.0)
    for i in range(1, 16):
        acc.handle_move(500, 250, t=i * 0.1)  # 1.5 s still, under the 2 s threshold
    batch = acc.drain()
    assert batch.dwell is not None
    assert int(batch.dwell.sum()) == 0
    assert batch.traffic is not None and int(batch.traffic.sum()) == 0


def test_mouse_gate_touched_and_self_calibrates() -> None:
    gate = ActivityGate()
    acc = _acc(screen_size=None, gate=gate)
    acc.handle_move(100, 50, t=10.0)
    assert gate.last_active_ts == 10.0
    acc.handle_move(200, 100, t=10.1)
    batch = acc.drain()
    assert acc.max_x >= 200
    assert acc.max_y >= 100
    assert batch.active_seconds == pytest.approx(0.1, abs=1e-6)
    assert acc.current_norm == (1.0, 1.0)


def test_mouse_collector_availability_shape() -> None:
    collector = MouseCollector()
    ok, reason = collector.available()
    assert isinstance(ok, bool)
    assert isinstance(reason, str)
    assert collector.name == "mouse"
    batch = collector.drain()
    assert isinstance(batch, Batch)


# --------------------------------------------------------------- window collector
def test_window_collector_counts_when_gate_active() -> None:
    gate = ActivityGate()
    gate.touch(100.0)
    sequence = iter(["Code.exe", "Firefox.exe"])
    wc = WindowCollector(gate=gate, poll_seconds=5.0, probe=lambda: next(sequence))
    assert wc.poll_once(100.0) == "code"
    assert wc.poll_once(105.0) == "browser"
    batch = wc.drain()
    assert batch.app_seconds == {"browser": pytest.approx(5.0)}
    assert wc.drain().app_seconds == {}


def test_window_collector_pauses_when_idle() -> None:
    gate = ActivityGate()
    gate.touch(100.0)
    wc = WindowCollector(gate=gate, poll_seconds=5.0, probe=lambda: "firefox")
    wc.poll_once(100.0)
    wc.poll_once(200.0)  # gate last active 100 -> idle
    wc.poll_once(205.0)
    assert wc.drain().app_seconds == {}


def test_window_collector_count_always_and_none_probe() -> None:
    values = iter(["firefox", None, "firefox", "firefox"])
    wc = WindowCollector(gate=None, count_always=True, poll_seconds=5.0, probe=lambda: next(values))
    wc.poll_once(0.0)
    wc.poll_once(5.0)
    wc.poll_once(10.0)  # probe None resets baseline
    wc.poll_once(15.0)
    assert wc.drain().app_seconds == {"browser": pytest.approx(5.0)}


def test_window_collector_discards_process_names() -> None:
    wc = WindowCollector(
        gate=None, count_always=True, poll_seconds=5.0, probe=lambda: "SECRET-PROC-789.exe"
    )
    wc.poll_once(0.0)
    wc.poll_once(5.0)
    batch = wc.drain()
    assert set(batch.app_seconds) <= set(CATEGORIES)
    assert "other" in batch.app_seconds
    assert "SECRET" not in str(batch.app_seconds)


def test_window_collector_default_cap_is_eight_hours() -> None:
    assert DAILY_CAP_SECONDS == 8.0 * 3600.0


def test_window_collector_daily_cap() -> None:
    base = 86400.0 * 20000
    wc = WindowCollector(gate=None, count_always=True, poll_seconds=3600.0, probe=lambda: "code")
    t = base
    wc.poll_once(t)
    for _ in range(8):
        t += 3601.0
        wc.poll_once(t)
    total = sum(wc.drain().app_seconds.values())
    assert total == pytest.approx(DAILY_CAP_SECONDS)


def test_window_collector_custom_probe_is_available() -> None:
    wc = WindowCollector(probe=lambda: "code")
    assert wc.available() == (True, "")


# --------------------------------------------------------------- health collector
def test_health_collector_reads_only_counts(tmp_path: Path, clock: FakeClock) -> None:
    home = tmp_path / "fakehome"
    downloads = home / "Downloads"
    desktop = home / "Desktop"
    trash = home / "Trash"
    for directory in (downloads, desktop, trash):
        directory.mkdir(parents=True)
    now = clock.now()
    old = now - 60 * 86400
    for name in ("old1.zip", "old2.pdf", "fresh.txt"):
        f = downloads / name
        f.write_bytes(b"x")
        if name != "fresh.txt":
            os.utime(f, (old, old))
    for name in ("a.txt", "b.lnk", ".hidden", "desktop.ini"):
        (desktop / name).write_bytes(b"x")
    (trash / "junk.bin").write_bytes(b"\0" * (2 * 1024 * 1024))

    repo = Repository(tmp_path / "h.sqlite", clock=clock)
    try:
        repo.add_ritual("tidy", int(clock.now()) - 5 * 86400)
        health = HealthCollector(
            repo=repo,
            clock=clock,
            home=home,
            downloads_dir=downloads,
            desktop_dir=desktop,
            trash_dir=trash,
        )
        assert health.available() == (True, "")
        signals = health.poll(now=clock.now())
        assert isinstance(signals, NeglectSignals)
        assert signals.downloads_old_files == 2
        assert signals.desktop_files == 2
        assert signals.trash_mb == pytest.approx(2.0, abs=0.05)
        assert 0.0 < signals.disk_used_fraction <= 1.0
        assert signals.uptime_days >= 0.0
        assert signals.days_since_tidy == pytest.approx(5.0, abs=0.01)
    finally:
        repo.close()


def test_health_collector_missing_directories_are_zero(tmp_path: Path, clock: FakeClock) -> None:
    home = tmp_path / "emptyhome"
    home.mkdir()
    health = HealthCollector(
        repo=None,
        clock=clock,
        home=home,
        downloads_dir=home / "nope-downloads",
        desktop_dir=home / "nope-desktop",
        trash_dir=home / "nope-trash",
    )
    signals = health.poll(now=clock.now())
    assert signals.downloads_old_files == 0
    assert signals.desktop_files == 0
    assert signals.trash_mb == 0.0
    assert signals.days_since_tidy == 0.0


# ---------------------------------------------------------------- stress sources
def test_disk_reading_thresholds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import lore.collect.stress_sources as ss

    class Usage:
        def __init__(self, used: float, total: float = 1.0) -> None:
            self.used = used
            self.total = total
            self.free = total - used

    monkeypatch.setattr(ss.shutil, "disk_usage", lambda _path: Usage(0.90))
    assert disk_reading(tmp_path).severity == 0.0
    monkeypatch.setattr(ss.shutil, "disk_usage", lambda _path: Usage(0.94))
    mid = disk_reading(tmp_path)
    assert mid.kind == "disk"
    assert mid.severity == pytest.approx(0.5, abs=1e-6)
    monkeypatch.setattr(ss.shutil, "disk_usage", lambda _path: Usage(0.98))
    assert disk_reading(tmp_path).severity == pytest.approx(1.0, abs=1e-6)
    monkeypatch.setattr(ss.shutil, "disk_usage", lambda _path: Usage(0.99))
    assert disk_reading(tmp_path).severity == 1.0


def test_disk_reading_handles_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import lore.collect.stress_sources as ss

    def boom(_path):
        raise OSError("no disk")

    monkeypatch.setattr(ss.shutil, "disk_usage", boom)
    assert disk_reading(tmp_path) == SourceReading("disk", 0.0)


def test_git_key_is_hashed() -> None:
    key = git_key("/home/someone/secret-project")
    assert key.startswith("git:")
    assert len(key) == 4 + 12
    assert "secret" not in key and "home" not in key
    assert key != git_key("/home/someone/other-project" * 2)
    int(key[4:], 16)


def test_git_dirty_severity_outside_a_repo_is_zero(tmp_path: Path) -> None:
    plain = tmp_path / "not-a-repo"
    plain.mkdir()
    assert git_dirty_severity(str(plain), 3.0) == 0.0
    assert git_dirty_severity(str(tmp_path / "missing"), 3.0) == 0.0


def test_custom_severity_parsing() -> None:
    py = sys.executable
    assert custom_severity("a", (py, "-c", "print('0.5')"), 1.0) == pytest.approx(0.5)
    assert custom_severity("a", (py, "-c", "print('5')"), 2.0) == pytest.approx(1.0)
    assert custom_severity("a", (py, "-c", "print('nope')"), 1.0) == 0.0
    assert custom_severity("a", (py, "-c", "import sys; sys.exit(1)"), 1.0) == 0.0
    assert custom_severity("a", ("definitely-not-a-command-xyz",), 1.0) == 0.0
    assert custom_severity("a", (py, "-c", "print('-1')"), 1.0) == 0.0
    assert custom_severity("a", (py, "-c", "print('0.5')"), 0.0) == 0.0


def test_collect_stress_respects_flags_and_keys(tmp_path: Path) -> None:
    assert collect_stress(StressConfig(disk_enabled=False)) == {}
    cfg = StressConfig(
        disk_enabled=False,
        git_enabled=False,
        git_repos=(str(tmp_path),),
        custom=(
            CustomStress(name="pain", command=(sys.executable, "-c", "print('0.25')"), max=0.5),
        ),
    )
    readings = collect_stress(cfg)
    assert set(readings) == {"cmd:pain"}
    assert readings["cmd:pain"].kind == "custom"
    assert readings["cmd:pain"].severity == pytest.approx(0.5)
    enabled = StressConfig(disk_enabled=True)
    monkeypatch_readings = collect_stress(enabled, home=tmp_path)
    assert "disk" in monkeypatch_readings
