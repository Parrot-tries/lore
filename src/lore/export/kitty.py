"""Kitty terminal config export."""

from __future__ import annotations

from lore.color.palette import Palette
from lore.export.base import header_comment


class KittyExporter:
    """Writes a kitty.conf color block."""

    name = "kitty"
    filename = "lore.kitty.conf"

    def render(self, palette: Palette) -> str:
        """Return the kitty config text."""
        p = palette
        lines = [
            header_comment(p),
            f"foreground {p.fg}",
            f"background {p.bg}",
            f"cursor {p.accent}",
            f"cursor_text_color {p.bg}",
            f"selection_foreground {p.fg}",
            f"selection_background {p.surface_alt}",
            f"url_color {p.info}",
            f"active_border_color {p.accent}",
            f"inactive_border_color {p.border}",
            f"active_tab_foreground {p.fg}",
            f"active_tab_background {p.surface_alt}",
            f"inactive_tab_foreground {p.fg_muted}",
            f"inactive_tab_background {p.surface}",
        ]
        for index, color in enumerate(p.ansi):
            lines.append(f"color{index} {color}")
        return "\n".join(lines) + "\n"
