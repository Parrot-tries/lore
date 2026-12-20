"""Mouse collector: pointer movement, dwell and clicks as coarse grid counts."""

from __future__ import annotations

import logging
import math
import sys
import threading
import time
from typing import Any

import numpy as np

from lore.clock import Clock
from lore.collect.base import ActivityGate, Batch
from lore.model.grids import empty_grid, stamp_point, stamp_segment

logger = logging.getLogger(__name__)

COALESCE_SECONDS = 0.05
STILLNESS_THRESHOLD = 2.0
STILLNESS_MOVE = 0.002
DWELL_UNIT_SECONDS = 0.1
ACTIVE_DT_CAP = 2.0


class MouseAccumulator:
    """Thread-safe accumulation of pointer samples into coarse grids."""

    def __init__(
        self,
        idle_seconds: float = 60.0,
        screen_size: tuple[int, int] | None = None,
        gate: ActivityGate | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.idle_seconds = float(idle_seconds)
        self.screen_size = screen_size
        self.gate = gate
        self.clock = clock
        self._lock = threading.Lock()
        self._traffic = empty_grid()
        self._dwell = empty_grid()
        self._clicks = empty_grid()
        self._active_seconds = 0.0
        self.max_x = 1.0
        self.max_y = 1.0
        self.prev_pos: tuple[float, float] | None = None
        self.prev_t: float | None = None
        self.last_sample_t = -1e18
        self.stillness = 0.0
        self.dwell_credit = 0.0
        self.current_norm: tuple[float, float] = (0.0, 0.0)

    def _now(self, t: float | None) -> float:
        if t is not None:
            return float(t)
        if self.clock is not None:
            return float(self.clock.now())
        return float(time.time())

    def _normalize(self, x: float, y: float) -> tuple[float, float]:
        if self.screen_size is not None:
            sw, sh = self.screen_size
            nx = float(x) / max(float(sw), 1.0)
            ny = float(y) / max(float(sh), 1.0)
        else:
            self.max_x = max(self.max_x, float(x))
            self.max_y = max(self.max_y, float(y))
            nx = float(x) / self.max_x
            ny = float(y) / self.max_y
        return (float(np.clip(nx, 0.0, 1.0)), float(np.clip(ny, 0.0, 1.0)))

    def handle_move(self, x: float, y: float, t: float | None = None) -> None:
        """Process one pointer movement sample."""
        now = self._now(t)
        with self._lock:
            pos = self._normalize(x, y)
            self.current_norm = pos
            if self.gate is not None:
                self.gate.touch(now)
            if now - self.last_sample_t < COALESCE_SECONDS:
                return
            dt = (now - self.prev_t) if self.prev_t is not None else None
            if self.prev_t is not None and self.prev_pos is not None and dt is not None:
                if dt <= self.idle_seconds and dt >= 0.0:
                    stamp_segment(self._traffic, self.prev_pos[0], self.prev_pos[1], pos[0], pos[1])
                    distance = math.hypot(pos[0] - self.prev_pos[0], pos[1] - self.prev_pos[1])
                    if distance < STILLNESS_MOVE:
                        self.stillness += dt
                        if self.stillness > STILLNESS_THRESHOLD:
                            self.dwell_credit += dt
                            units = int(self.dwell_credit / DWELL_UNIT_SECONDS)
                            if units > 0:
                                stamp_point(self._dwell, pos[0], pos[1], units)
                                self.dwell_credit -= units * DWELL_UNIT_SECONDS
                    else:
                        self.stillness = 0.0
                        self.dwell_credit = 0.0
                    if dt <= ACTIVE_DT_CAP:
                        self._active_seconds += dt
                else:
                    self.stillness = 0.0
                    self.dwell_credit = 0.0
            else:
                self.stillness = 0.0
                self.dwell_credit = 0.0
            self.prev_pos = pos
            self.prev_t = now
            self.last_sample_t = now

    def handle_click(
        self, x: float, y: float, t: float | None = None, *, pressed: bool = True
    ) -> None:
        """Process a press event (releases are ignored)."""
        if not pressed:
            return
        now = self._now(t)
        with self._lock:
            pos = self._normalize(x, y)
            self.current_norm = pos
            if self.gate is not None:
                self.gate.touch(now)
            stamp_point(self._clicks, pos[0], pos[1])

    def drain(self) -> Batch:
        """Return accumulated grids and seconds, resetting the accumulators."""
        with self._lock:
            batch = Batch(
                traffic=self._traffic.copy(),
                dwell=self._dwell.copy(),
                clicks=self._clicks.copy(),
                active_seconds=self._active_seconds,
            )
            self._traffic[:] = 0
            self._dwell[:] = 0
            self._clicks[:] = 0
            self._active_seconds = 0.0
        return batch


class MouseCollector:
    """Collector wrapping pynput.mouse.Listener (pointer only, never keys)."""

    name = "mouse"

    def __init__(
        self,
        idle_seconds: float = 60.0,
        gate: ActivityGate | None = None,
        screen_size: tuple[int, int] | None = None,
    ) -> None:
        self.idle_seconds = idle_seconds
        self.gate = gate
        self.screen_size = screen_size
        self.accumulator = MouseAccumulator(
            idle_seconds=idle_seconds, screen_size=screen_size, gate=gate
        )
        self._listener: Any = None
        self._reason = ""

    def available(self) -> tuple[bool, str]:
        """Return whether the pynput mouse listener can be imported."""
        try:
            from pynput import mouse as _probe  # noqa: F401
        except Exception as exc:  # pragma: no cover - depends on environment
            return (
                False,
                f"pynput.mouse is not available ({exc}); pip install lore-desktop[collect]",
            )
        return True, ""

    def start(self) -> None:
        """Start the listener thread; failures leave the collector idle."""
        ok, reason = self.available()
        if not ok:
            self._reason = reason
            logger.warning("mouse collector unavailable: %s", reason)
            return
        try:
            if self.screen_size is None:
                from lore.desktop.wallpaper import detect_display_size

                self.screen_size = detect_display_size()
                self.accumulator.screen_size = self.screen_size
            from pynput import mouse as pynput_mouse

            self._listener = pynput_mouse.Listener(on_move=self._on_move, on_click=self._on_click)
            self._listener.daemon = True
            self._listener.start()
        except Exception as exc:  # pragma: no cover - depends on environment
            self._reason = str(exc)
            self._listener = None
            logger.warning("mouse listener failed to start: %s", exc)

    def _on_move(self, x: float, y: float) -> None:  # pragma: no cover - needs a display
        self.accumulator.handle_move(float(x), float(y), time.time())

    def _on_click(self, x: float, y: float, *_args: object) -> None:  # pragma: no cover
        pressed = bool(_args[-1]) if _args else True
        self.accumulator.handle_click(float(x), float(y), time.time(), pressed=pressed)

    def stop(self) -> None:
        """Stop the listener thread."""
        listener = self._listener
        self._listener = None
        if listener is not None:
            try:
                listener.stop()
            except Exception:  # pragma: no cover - best effort
                logger.debug("listener stop failed", exc_info=True)

    def drain(self) -> Batch:
        """Return accumulated data via the accumulator."""
        return self.accumulator.drain()


def self_calibrating_size() -> tuple[int, int] | None:
    """Return the primary display size when the platform can report it."""
    if sys.platform == "win32":
        from lore.desktop.wallpaper import detect_display_size

        return detect_display_size()
    return None
