"""Active-app category collector: category seconds only, names are discarded."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable

from lore.clock import Clock
from lore.collect.base import ActivityGate, Batch
from lore.model.categories import categorize

logger = logging.getLogger(__name__)

POLL_SECONDS = 5.0
DAILY_CAP_SECONDS = 8.0 * 3600.0


def _run_quiet(cmd: list[str], timeout: float = 2.0) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, shell=False, check=False
        )
    except Exception:
        return None


def probe_active_process() -> str | None:
    """Return the foreground process name, or None when unavailable."""
    try:
        if sys.platform == "win32":
            import ctypes

            import psutil

            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return None
            pid = ctypes.c_ulong(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == 0:
                return None
            return str(psutil.Process(pid.value).name())
        if sys.platform == "darwin":
            script = (
                'tell application "System Events" to get name of first application '
                "process whose frontmost is true"
            )
            result = _run_quiet(["osascript", "-e", script])
            if result is None or result.returncode != 0:
                return None
            return result.stdout.strip() or None
        if os.environ.get("WAYLAND_DISPLAY") or (
            os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
        ):
            return None
        import psutil

        result = _run_quiet(["xdotool", "getactivewindow", "getwindowpid"])
        if result is not None and result.returncode == 0 and result.stdout.strip().isdigit():
            return str(psutil.Process(int(result.stdout.strip())).name())
        active = _run_quiet(["xprop", "-root", "_NET_ACTIVE_WINDOW"])
        if active is None or active.returncode != 0:
            return None
        parts = active.stdout.strip().split("#")[-1].split(",")[-1].strip()
        window_id = parts.split()[0] if parts else ""
        if not window_id.startswith("0x"):
            return None
        pid_out = _run_quiet(["xprop", "-id", window_id, "_NET_WM_PID"])
        if pid_out is None or pid_out.returncode != 0 or "=" not in pid_out.stdout:
            return None
        value = pid_out.stdout.split("=")[-1].strip()
        if not value.isdigit():
            return None
        return str(psutil.Process(int(value)).name())
    except Exception:
        logger.debug("active process probe failed", exc_info=True)
        return None


def window_available() -> tuple[bool, str]:
    """Return whether active-app detection can work on this session."""
    if sys.platform == "win32":
        try:
            import psutil  # noqa: F401
        except Exception:
            return False, "psutil is missing; pip install lore-desktop[collect]"
        return True, ""
    if sys.platform == "darwin":
        if shutil.which("osascript") is None:
            return False, "osascript not found"
        return True, ""
    if os.environ.get("WAYLAND_DISPLAY") or (
        os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
    ):
        return False, "Wayland session: active-app detection is unavailable"
    if shutil.which("xdotool") is None and shutil.which("xprop") is None:
        return False, "install xdotool or xprop for X11 active-app detection"
    try:
        import psutil  # noqa: F401
    except Exception:
        return False, "psutil is missing; pip install lore-desktop[collect]"
    return True, ""


class WindowCollector:
    """Accumulates seconds per app category by polling every few seconds."""

    name = "window"

    def __init__(
        self,
        gate: ActivityGate | None = None,
        poll_seconds: float = POLL_SECONDS,
        idle_seconds: float = 60.0,
        count_always: bool = False,
        clock: Clock | None = None,
        probe: Callable[[], str | None] | None = None,
    ) -> None:
        self.gate = gate
        self.poll_seconds = float(poll_seconds)
        self.idle_seconds = float(idle_seconds)
        self.count_always = bool(count_always)
        self.clock = clock
        self.probe = probe or probe_active_process
        self._lock = threading.Lock()
        self._app_seconds: dict[str, float] = {}
        self._last_poll_t: float | None = None
        self._day_seconds = 0.0
        self._day = ""
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def _now(self) -> float:
        return float(self.clock.now()) if self.clock is not None else time.time()

    def available(self) -> tuple[bool, str]:
        """Return whether active-app detection is available."""
        if self.probe is not None and self.probe is not probe_active_process:
            return True, ""
        return window_available()

    def poll_once(self, now: float | None = None) -> str | None:
        """Poll the foreground app once and account elapsed seconds to its category."""
        timestamp = self._now() if now is None else float(now)
        day = str(int(timestamp // 86400))
        if day != self._day:
            self._day = day
            self._day_seconds = 0.0
        name = self.probe()
        if not name:
            self._last_poll_t = None
            return None
        category = categorize(name)
        if self._last_poll_t is not None:
            dt = max(0.0, min(timestamp - self._last_poll_t, self.poll_seconds * 2.0 + 1.0))
            active = self.count_always or (
                self.gate is not None and self.gate.is_active(timestamp, self.idle_seconds)
            )
            if active and dt > 0.0:
                allowed = min(dt, max(0.0, DAILY_CAP_SECONDS - self._day_seconds))
                if allowed > 0.0:
                    with self._lock:
                        self._app_seconds[category] = self._app_seconds.get(category, 0.0) + allowed
                    self._day_seconds += allowed
        self._last_poll_t = timestamp
        return category

    def _loop(self) -> None:  # pragma: no cover - background thread
        while not self._stop_event.is_set():
            try:
                self.poll_once()
            except Exception:
                logger.debug("window poll failed", exc_info=True)
            self._stop_event.wait(self.poll_seconds)

    def start(self) -> None:
        """Start the polling thread."""
        if self._thread is not None and self._thread.is_alive():
            return
        ok, reason = self.available()
        if not ok:
            logger.info("window collector unavailable: %s", reason)
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="lore-window", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the polling thread."""
        self._stop_event.set()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)

    def drain(self) -> Batch:
        """Return accumulated category seconds and reset."""
        with self._lock:
            seconds = dict(self._app_seconds)
            self._app_seconds.clear()
        return Batch(app_seconds=seconds)
