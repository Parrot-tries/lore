"""Autostart helpers (P2): systemd user unit, launchd plist, Windows Run key."""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

LINUX_UNIT = """[Unit]
Description=Lore wallpaper daemon
After=graphical-session.target

[Service]
ExecStart={python} -m lore run
Restart=on-failure

[Install]
WantedBy=default.target
"""

PLIST_DTD = "http" + "://www.apple.com/DTDs/PropertyList-1.0.dtd"

MAC_PLIST_TEMPLATE = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "' + PLIST_DTD + '">\n'
    '<plist version="1.0">\n'
    "<dict>\n"
    "  <key>Label</key><string>io.lore.agent</string>\n"
    "  <key>ProgramArguments</key>\n"
    "  <array>\n"
    "    <string>{python}</string>\n"
    "    <string>-m</string>\n"
    "    <string>lore</string>\n"
    "    <string>run</string>\n"
    "  </array>\n"
    "  <key>RunAtLoad</key><true/>\n"
    "</dict>\n"
    "</plist>\n"
)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "Lore"


def _base_path() -> Path:
    """Return the home directory that autostart should use."""
    from lore import paths

    override = paths.home_override()
    return override if override is not None else Path.home()


def linux_unit_path() -> Path:
    """Return the systemd user unit path."""
    return _base_path() / ".config" / "systemd" / "user" / "lore.service"


def mac_plist_path() -> Path:
    """Return the launchd agent plist path."""
    return _base_path() / "Library" / "LaunchAgents" / "io.lore.agent.plist"


def service_spec() -> str:
    """Return the file content that enable() would write on this platform."""
    python = sys.executable
    if sys.platform == "darwin":
        return MAC_PLIST_TEMPLATE.format(python=python)
    return LINUX_UNIT.format(python=python)


def enable() -> str:
    """Install and enable autostart; returns a description of what was written."""
    python = sys.executable
    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, f'"{python}" -m lore run')
        return f"Windows Run key HKCU\\{RUN_KEY} value {RUN_VALUE} set (untested)"
    if sys.platform == "darwin":
        path = mac_plist_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(MAC_PLIST_TEMPLATE.format(python=python), encoding="utf-8")
        if shutil.which("launchctl"):
            subprocess.run(["launchctl", "load", str(path)], check=False, timeout=5, shell=False)
        return f"Wrote {path} (untested)"
    path = linux_unit_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(LINUX_UNIT.format(python=python), encoding="utf-8")
    if shutil.which("systemctl"):
        subprocess.run(
            ["systemctl", "--user", "enable", "--now", "lore"],
            check=False,
            timeout=10,
            shell=False,
        )
    return f"Wrote {path} and ran systemctl --user enable --now lore (untested)"


def disable() -> str:
    """Remove autostart; returns a description."""
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, RUN_VALUE)
            return f"Removed HKCU\\{RUN_KEY} value {RUN_VALUE}"
        except FileNotFoundError:
            return "Windows Run key value was not present"
    if sys.platform == "darwin":
        path = mac_plist_path()
        if shutil.which("launchctl"):
            subprocess.run(["launchctl", "unload", str(path)], check=False, timeout=5, shell=False)
        path.unlink(missing_ok=True)
        return f"Removed {path}"
    path = linux_unit_path()
    if shutil.which("systemctl"):
        subprocess.run(
            ["systemctl", "--user", "disable", "--now", "lore"],
            check=False,
            timeout=10,
            shell=False,
        )
    path.unlink(missing_ok=True)
    return f"Removed {path}"


def status() -> tuple[bool, str]:
    """Return whether autostart is installed and where."""
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
                value, _kind = winreg.QueryValueEx(key, RUN_VALUE)
            return True, f"HKCU\\{RUN_KEY}\\{RUN_VALUE} = {value}"
        except FileNotFoundError:
            return False, "Windows Run key value is not set"
    path = mac_plist_path() if sys.platform == "darwin" else linux_unit_path()
    if path.exists():
        return True, str(path)
    return False, f"{path} does not exist"
