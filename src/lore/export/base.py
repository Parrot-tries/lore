"""Exporter protocol and shared helpers."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol

from lore import __version__
from lore.color.palette import Palette

NO_NETWORK_SENTENCE = "Generated locally. Lore has no network access."
ANSI_ORDER = (
    "Black",
    "Red",
    "Green",
    "Yellow",
    "Blue",
    "Magenta",
    "Cyan",
    "White",
    "BrightBlack",
    "BrightRed",
    "BrightGreen",
    "BrightYellow",
    "BrightBlue",
    "BrightMagenta",
    "BrightCyan",
    "BrightWhite",
)


class Exporter(Protocol):
    """Turns a palette into a theme file for one target app."""

    name: str
    filename: str

    def render(self, palette: Palette) -> str:
        """Return the file content for this exporter."""
        ...


def header_line(palette: Palette) -> str:
    """Return the plain sentence used in every header."""
    return f"Lore {__version__} theme, {palette.as_of}. {NO_NETWORK_SENTENCE}"


def header_comment(palette: Palette, marker: str = "#") -> str:
    """Return a comment header for a line-comment format."""
    return f"{marker} {header_line(palette)}"


def atomic_write(path: Path, content: str) -> None:
    """Write text atomically: temp file then os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(content, encoding="utf-8", newline="\n")
    os.replace(temp, path)
