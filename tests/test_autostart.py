"""Autostart enable/disable/status with a temporary LORE_HOME.

These tests force Linux/macOS platforms so the systemd/launchd files
land under the temporary home directory instead of touching the real
user directories or the Windows registry.
"""

from __future__ import annotations

import pytest

from lore.cli import main


def _out(capsys: pytest.CaptureFixture[str]) -> str:
    return capsys.readouterr().out


@pytest.fixture()
def temp_home(tmp_path, monkeypatch):
    """Point LORE_HOME at tmp_path and force a Linux platform."""
    monkeypatch.setenv("LORE_HOME", str(tmp_path))
    monkeypatch.setattr("sys.platform", "linux")
    return tmp_path


def test_autostart_enable_writes_unit_file(temp_home, capsys) -> None:
    assert main(["init", "--yes"]) == 0
    _out(capsys)
    unit = temp_home / ".config" / "systemd" / "user" / "lore.service"
    assert not unit.exists()
    assert main(["autostart", "enable"]) == 0
    text = _out(capsys)
    assert unit.exists()
    content = unit.read_text(encoding="utf-8")
    assert "[Unit]" in content
    assert "Description=Lore wallpaper daemon" in content
    assert str(unit) in text


def test_autostart_disable_removes_unit_file(temp_home, capsys) -> None:
    assert main(["init", "--yes"]) == 0
    _out(capsys)
    unit = temp_home / ".config" / "systemd" / "user" / "lore.service"
    assert main(["autostart", "enable"]) == 0
    _out(capsys)
    assert unit.exists()
    assert main(["autostart", "disable"]) == 0
    _out(capsys)
    assert not unit.exists()


def test_autostart_status_before_and_after(temp_home, capsys) -> None:
    assert main(["init", "--yes"]) == 0
    _out(capsys)
    assert main(["autostart", "status"]) == 0
    assert "disabled" in _out(capsys).lower()
    assert main(["autostart", "enable"]) == 0
    _out(capsys)
    assert main(["autostart", "status"]) == 0
    assert "enabled" in _out(capsys).lower()


def test_autostart_macos_plist(temp_home, monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.platform", "darwin")
    plist = temp_home / "Library" / "LaunchAgents" / "io.lore.agent.plist"
    assert main(["init", "--yes"]) == 0
    _out(capsys)
    assert not plist.exists()
    assert main(["autostart", "enable"]) == 0
    _out(capsys)
    assert plist.exists()
    content = plist.read_text(encoding="utf-8")
    assert "io.lore.agent" in content
    assert main(["autostart", "status"]) == 0
    assert "enabled" in _out(capsys).lower()
    assert main(["autostart", "disable"]) == 0
    _out(capsys)
    assert not plist.exists()
    assert main(["autostart", "status"]) == 0
    assert "disabled" in _out(capsys).lower()
