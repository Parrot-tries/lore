"""Exporters: all 9 targets parse, carry palette values and the no-network header."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

try:  # Python 3.11+
    import tomllib
except ImportError:  # pragma: no cover - Python 3.10
    import tomli as tomllib

from lore.export import EXPORTERS, export_all, resolve_targets
from lore.export.base import NO_NETWORK_SENTENCE, atomic_write

HEX = re.compile(r"^#[0-9a-f]{6}$")
ALL_TARGETS = [
    "json",
    "css",
    "vscode",
    "terminal",
    "alacritty",
    "kitty",
    "gtk",
    "windows-terminal",
    "xresources",
]
EXPECTED_FILES = {
    "lore-palette.json",
    "lore.css",
    "lore.vscode-settings.json",
    "lore.ansi.txt",
    "lore.alacritty.toml",
    "lore.kitty.conf",
    "lore.gtk.css",
    "lore.wt.json",
    "lore.Xresources",
}


def test_resolve_targets() -> None:
    assert resolve_targets(["all"]) == list(EXPORTERS)
    assert resolve_targets(["json", "css", "json"]) == ["json", "css"]
    assert resolve_targets(["all", "css"]) == list(EXPORTERS)
    with pytest.raises(ValueError):
        resolve_targets(["nope"])
    assert set(resolve_targets(["all"])) == set(ALL_TARGETS)


def test_export_all_writes_nine_files(palette, tmp_path: Path) -> None:
    written = export_all(palette, tmp_path, ["all"])
    names = {path.name for path in written}
    assert names == EXPECTED_FILES
    files_here = sorted(p.name for p in tmp_path.iterdir() if p.is_file())
    assert files_here == sorted(EXPECTED_FILES)
    for path in written:
        assert path.read_text(encoding="utf-8").strip() != ""


def test_export_all_creates_missing_directory(palette, tmp_path: Path) -> None:
    target = tmp_path / "a" / "b" / "themes"
    written = export_all(palette, target, ["json"])
    assert len(written) == 1
    assert written[0].parent == target


def test_json_export_contains_everything(palette, tmp_path: Path) -> None:
    export_all(palette, tmp_path, ["json"])
    data = json.loads((tmp_path / "lore-palette.json").read_text(encoding="utf-8"))
    for field in (
        "bg",
        "surface",
        "surface_alt",
        "border",
        "fg",
        "fg_muted",
        "accent",
        "accent2",
        "accent3",
        "danger",
        "warn",
        "ok",
        "info",
        "gold",
    ):
        assert HEX.match(data[field]), field
        assert data[field] == getattr(palette, field)
    assert data["ansi"] == list(palette.ansi)
    assert data["meta"]["version"]
    assert data["meta"]["as_of"] == palette.as_of
    assert data["meta"]["mode"] == "dark"
    assert data["meta"]["hue"] == round(palette.hue, 2)
    assert NO_NETWORK_SENTENCE in data["meta"]["note"]


def test_vscode_export_is_valid_json(palette, tmp_path: Path) -> None:
    export_all(palette, tmp_path, ["vscode"])
    data = json.loads((tmp_path / "lore.vscode-settings.json").read_text(encoding="utf-8"))
    custom = data["workbench.colorCustomizations"]
    assert custom["editor.background"] == palette.bg
    assert custom["editor.foreground"] == palette.fg
    assert custom["terminal.ansiBlack"] == palette.ansi[0]
    assert custom["terminal.ansiBrightWhite"] == palette.ansi[15]
    assert len([k for k in custom if k.startswith("terminal.ansi")]) == 16
    tokens = data["editor.tokenColorCustomizations"]
    assert tokens["keywords"] == palette.accent
    assert NO_NETWORK_SENTENCE in data["_lore"]


def test_windows_terminal_export(palette, tmp_path: Path) -> None:
    export_all(palette, tmp_path, ["windows-terminal"])
    data = json.loads((tmp_path / "lore.wt.json").read_text(encoding="utf-8"))
    scheme = data["scheme"]
    assert scheme["name"] == "Lore"
    assert scheme["background"] == palette.bg
    assert scheme["foreground"] == palette.fg
    assert scheme["cursorColor"] == palette.accent
    assert scheme["black"] == palette.ansi[0]
    assert scheme["purple"] == palette.ansi[5]
    assert scheme["brightWhite"] == palette.ansi[15]
    assert NO_NETWORK_SENTENCE in data["_lore"]


def test_css_export(palette, tmp_path: Path) -> None:
    export_all(palette, tmp_path, ["css"])
    text = (tmp_path / "lore.css").read_text(encoding="utf-8")
    assert text.startswith("/*")
    assert NO_NETWORK_SENTENCE in text
    assert ":root {" in text
    for field in ("bg", "surface", "surface-alt", "fg", "fg-muted", "accent", "gold"):
        assert f"--lore-{field}:" in text
    for index, color in enumerate(palette.ansi):
        assert f"--lore-ansi-{index}: {color};" in text


def test_terminal_export(palette, tmp_path: Path) -> None:
    export_all(palette, tmp_path, ["terminal"])
    text = (tmp_path / "lore.ansi.txt").read_text(encoding="utf-8")
    assert NO_NETWORK_SENTENCE in text
    assert "\x1b[48;2;" in text
    lines = text.strip().splitlines()
    last16 = lines[-16:]
    assert last16 == list(palette.ansi)


def test_alacritty_export_parses_as_toml(palette, tmp_path: Path) -> None:
    export_all(palette, tmp_path, ["alacritty"])
    text = (tmp_path / "lore.alacritty.toml").read_text(encoding="utf-8")
    assert NO_NETWORK_SENTENCE in text
    data = tomllib.loads(text)
    assert data["colors"]["primary"]["background"] == palette.bg
    assert data["colors"]["primary"]["foreground"] == palette.fg
    assert data["colors"]["normal"]["black"] == palette.ansi[0]
    assert data["colors"]["bright"]["white"] == palette.ansi[15]
    assert data["colors"]["cursor"]["cursor"] == palette.accent


def test_kitty_export(palette, tmp_path: Path) -> None:
    export_all(palette, tmp_path, ["kitty"])
    text = (tmp_path / "lore.kitty.conf").read_text(encoding="utf-8")
    assert NO_NETWORK_SENTENCE in text
    assert f"foreground {palette.fg}" in text
    assert f"background {palette.bg}" in text
    for index, color in enumerate(palette.ansi):
        assert f"color{index} {color}" in text


def test_gtk_export(palette, tmp_path: Path) -> None:
    export_all(palette, tmp_path, ["gtk"])
    text = (tmp_path / "lore.gtk.css").read_text(encoding="utf-8")
    assert NO_NETWORK_SENTENCE in text
    assert f"@define-color theme_bg_color {palette.bg};" in text
    assert f"@define-color theme_fg_color {palette.fg};" in text
    assert f"@define-color accent_color {palette.accent};" in text


def test_xresources_export(palette, tmp_path: Path) -> None:
    export_all(palette, tmp_path, ["xresources"])
    text = (tmp_path / "lore.Xresources").read_text(encoding="utf-8")
    assert NO_NETWORK_SENTENCE in text
    assert f"*.background: {palette.bg}" in text
    assert f"*.foreground: {palette.fg}" in text
    for index, color in enumerate(palette.ansi):
        assert f"*.color{index}: {color}" in text


def test_every_export_mentions_no_network(palette, tmp_path: Path) -> None:
    written = export_all(palette, tmp_path, ["all"])
    for path in written:
        text = path.read_text(encoding="utf-8")
        assert NO_NETWORK_SENTENCE in text, path.name


def test_atomic_write_replaces_and_leaves_no_temp(tmp_path: Path) -> None:
    target = tmp_path / "sub" / "file.txt"
    atomic_write(target, "one\n")
    atomic_write(target, "two\n")
    assert target.read_text(encoding="utf-8") == "two\n"
    assert [p.name for p in target.parent.iterdir()] == ["file.txt"]
