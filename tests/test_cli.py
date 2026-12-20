"""CLI end-to-end with a temporary LORE_HOME; no real home directory is touched."""

from __future__ import annotations

import json
import re

import pytest
from PIL import Image

from lore import __version__, paths
from lore.cli import main
from lore.clock import SystemClock
from lore.collect.health import HealthCollector
from lore.collect.mouse import MouseCollector
from lore.collect.window import WindowCollector
from lore.model.neglect import NeglectSignals
from lore.store.repo import Repository


def _out(capsys: pytest.CaptureFixture[str]) -> str:
    return capsys.readouterr().out


def _err(capsys: pytest.CaptureFixture[str]) -> str:
    return capsys.readouterr().err


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as info:
        main(["--version"])
    assert info.value.code == 0
    assert f"lore {__version__}" in _out(capsys)


def test_init_requires_consent_when_non_interactive(capsys) -> None:
    assert main(["init"]) == 2
    assert "lore init --yes" in _err(capsys)
    assert not paths.config_path().exists()


def test_init_yes_writes_config_and_is_idempotent(capsys) -> None:
    assert main(["init", "--yes"]) == 0
    out = _out(capsys)
    assert "Wrote" in out
    assert paths.config_path().exists()
    assert paths.db_path().exists()
    text = paths.config_path().read_text(encoding="utf-8")
    assert "consent = true" in text
    assert assert_has_privacy_lines(out)
    assert main(["init", "--yes"]) == 0
    assert "already initialized" in _out(capsys)


def assert_has_privacy_lines(text: str) -> bool:
    for needle in ("Never collected: window titles", "no network code"):
        assert needle in text
    return True


def test_render_status_export_and_rituals(capsys, tmp_path) -> None:
    assert main(["init", "--yes"]) == 0
    _out(capsys)
    out_png = tmp_path / "wall.png"
    assert main(["render", "--size", "160x90", "--out", str(out_png)]) == 0
    printed = _out(capsys).strip()
    assert printed.endswith("wall.png")
    with Image.open(out_png) as img:
        assert img.size == (160, 90)
        assert img.info["lore:version"] == __version__
    assert (
        main(
            [
                "render",
                "--size",
                "160x90",
                "--mode",
                "light",
                "--style",
                "paper",
                "--out",
                str(tmp_path / "light.png"),
            ]
        )
        == 0
    )
    _out(capsys)
    assert main(["render", "--size", "160x90", "--fast", "--out", str(tmp_path / "fast.png")]) == 0
    _out(capsys)
    assert (
        main(
            [
                "render",
                "--size",
                "160x90",
                "--as-of",
                SystemClock().today(),
                "--out",
                str(tmp_path / "asof.png"),
            ]
        )
        == 0
    )
    _out(capsys)

    assert main(["status", "--json"]) == 0
    payload = json.loads(_out(capsys))
    for key in (
        "maturity",
        "active_hours",
        "neglect",
        "dust",
        "open_cracks",
        "gold_scars",
        "signature_hue",
        "mode",
        "palette",
    ):
        assert key in payload
    assert payload["maturity"] == 0.0
    assert "ansi" in payload["palette"] and len(payload["palette"]["ansi"]) == 16

    assert main(["status"]) == 0
    text = _out(capsys)
    assert "Lore status" in text
    assert "maturity" in text and "neglect index" in text
    assert "\x1b[48;2;" in text

    export_dir = tmp_path / "exports"
    assert main(["export", "--target", "all", "--out", str(export_dir)]) == 0
    lines = [line for line in _out(capsys).strip().splitlines() if line]
    assert len(lines) == 9
    assert len(list(export_dir.iterdir())) == 9
    assert main(["export", "--target", "json", "css", "--out", str(tmp_path / "e2")]) == 0
    assert len([line for line in _out(capsys).strip().splitlines() if line]) == 2

    assert main(["wipe"]) == 0
    assert "Wiped" in _out(capsys)
    assert main(["tidy"]) == 0
    assert "Tidied" in _out(capsys)
    assert main(["pause"]) == 0
    assert "Paused" in _out(capsys)
    assert main(["resume"]) == 0
    assert "Resumed" in _out(capsys)
    repo = Repository(paths.db_path(), clock=SystemClock())
    try:
        assert repo.get_meta("paused") == "0"
        assert repo.last_ritual("wipe") is not None
        assert repo.last_ritual("tidy") is not None
        assert repo.get_meta("install_id") is not None
    finally:
        repo.close()


def test_privacy_report_and_purge(capsys, tmp_path) -> None:
    assert main(["init", "--yes"]) == 0
    _out(capsys)
    assert main(["render", "--size", "160x90", "--out", str(tmp_path / "w.png")]) == 0
    _out(capsys)
    assert main(["privacy"]) == 0
    text = _out(capsys)
    assert "Lore privacy report" in text
    assert "never stored" in text
    assert "lore purge --yes" in text
    assert "row counts" in text
    assert "heatmap" in text
    assert main(["purge"]) == 2
    assert "--yes" in _err(capsys)
    assert paths.db_path().exists()
    assert main(["purge", "--yes"]) == 0
    assert "Database deleted" in _out(capsys)
    assert not paths.db_path().exists()
    assert main(["purge", "--yes"]) == 0
    assert "Nothing to purge" in _out(capsys)
    assert main(["privacy"]) == 0
    assert "No database yet" in _out(capsys)


def test_doctor_lists_capabilities(capsys) -> None:
    assert main(["doctor"]) == 0
    text = _out(capsys)
    for label in (
        "mouse collector",
        "window collector",
        "wallpaper method",
        "display size",
        "psutil",
        "git",
        "writable dirs",
    ):
        assert label in text, label


def test_bad_arguments_return_two(capsys, tmp_path) -> None:
    assert main(["render", "--size", "abc"]) == 2
    assert "invalid size" in _err(capsys)
    assert main(["render", "--size", "4x4"]) == 2
    assert "out of range" in _err(capsys)
    assert main(["export", "--target", "nope", "--out", str(tmp_path)]) == 2
    assert "unknown export target" in _err(capsys)
    assert main(["run", "--once"]) == 2
    assert "lore init" in _err(capsys)


def test_demo_and_home_flag(capsys, tmp_path) -> None:
    demo_dir = tmp_path / "demo"
    assert (
        main(["demo", "--days", "3", "--seed", "7", "--persona", "gamer", "--out", str(demo_dir)])
        == 0
    )
    text = _out(capsys)
    assert "persona=gamer" in text
    assert (demo_dir / "lore.toml").exists()
    assert (demo_dir / "lore.sqlite").exists()
    out_png = tmp_path / "demo.png"
    assert main(["--home", str(demo_dir), "render", "--size", "160x90", "--out", str(out_png)]) == 0
    _out(capsys)
    assert out_png.exists()
    assert main(["--home", str(demo_dir), "status", "--json"]) == 0
    payload = json.loads(_out(capsys))
    assert payload["active_hours"] > 0
    assert main(["demo", "--days", "0", "--out", str(tmp_path / "zero")]) == 2
    assert "--days" in _err(capsys)


def test_timelapse_command(capsys, tmp_path) -> None:
    out_gif = tmp_path / "lapse.gif"
    assert (
        main(["timelapse", "--days", "3", "--fps", "4", "--size", "160x90", "--out", str(out_gif)])
        == 0
    )
    assert _out(capsys).strip().endswith("lapse.gif")
    with Image.open(out_gif) as gif:
        assert gif.n_frames == 3


def test_render_demo_state_flag(capsys, tmp_path) -> None:
    out_png = tmp_path / "demo-state.png"
    assert main(["render", "--demo-state", "--size", "160x90", "--out", str(out_png)]) == 0
    assert out_png.exists()
    assert _out(capsys).strip().endswith("demo-state.png")


def test_run_once_uses_daemon_without_os_side_effects(capsys, tmp_path, monkeypatch) -> None:
    assert main(["init", "--yes"]) == 0
    _out(capsys)
    cfg_file = paths.config_path()
    lines = cfg_file.read_text(encoding="utf-8").splitlines()
    replaced = []
    for line in lines:
        if line.startswith("width = 0"):
            line = "width = 160"
        elif line.startswith("height = 0"):
            line = "height = 90"
        elif line.startswith("apply_wallpaper = true"):
            line = "apply_wallpaper = false"
        replaced.append(line)
    cfg_file.write_text("\n".join(replaced) + "\n", encoding="utf-8")

    monkeypatch.setattr(MouseCollector, "start", lambda self: None)
    monkeypatch.setattr(WindowCollector, "start", lambda self: None)
    monkeypatch.setattr(
        HealthCollector,
        "poll",
        lambda self, now=None: NeglectSignals(
            uptime_days=0.0,
            downloads_old_files=0,
            desktop_files=0,
            trash_mb=0.0,
            disk_used_fraction=0.5,
            days_since_tidy=0.0,
        ),
    )
    monkeypatch.setattr("lore.collect.stress_sources.collect_stress", lambda *a, **k: {})

    assert main(["run", "--once"]) == 0
    out = _out(capsys)
    assert re.search(r"Tick complete: flushed=True opened=0 healed=0 rendered=True", out)
    err = _err(capsys)
    assert "step error" not in err
    wallpapers = list(paths.cache_dir().glob("wallpaper-*.png"))
    assert len(wallpapers) == 1
    with Image.open(wallpapers[0]) as img:
        assert img.size == (160, 90)
    assert list((paths.data_dir() / "exports").iterdir())
