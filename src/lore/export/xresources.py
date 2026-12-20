"""Xresources export."""

from __future__ import annotations

from lore.color.palette import Palette
from lore.export.base import header_comment


class XresourcesExporter:
    """Writes an Xresources color block."""

    name = "xresources"
    filename = "lore.Xresources"

    def render(self, palette: Palette) -> str:
        """Return the Xresources text."""
        p = palette
        lines = [
            header_comment(p),
            f"*.foreground: {p.fg}",
            f"*.background: {p.bg}",
            f"*.cursorColor: {p.accent}",
            f"*.highlightColor: {p.surface_alt}",
            f"*.highlightTextColor: {p.fg}",
        ]
        for index, color in enumerate(p.ansi):
            lines.append(f"*.color{index}: {color}")
        return "\n".join(lines) + "\n"
