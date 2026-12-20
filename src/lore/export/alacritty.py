"""Alacritty TOML export."""

from __future__ import annotations

from lore.color.palette import Palette
from lore.export.base import header_comment

NORMAL_NAMES = ("black", "red", "green", "yellow", "blue", "magenta", "cyan", "white")


class AlacrittyExporter:
    """Writes an Alacritty color scheme as TOML."""

    name = "alacritty"
    filename = "lore.alacritty.toml"

    def render(self, palette: Palette) -> str:
        """Return the TOML text."""
        p = palette
        lines = [
            header_comment(p),
            "",
            "[colors.primary]",
            f'background = "{p.bg}"',
            f'foreground = "{p.fg}"',
            "",
            "[colors.cursor]",
            f'text = "{p.bg}"',
            f'cursor = "{p.accent}"',
            "",
            "[colors.selection]",
            f'text = "{p.fg}"',
            f'background = "{p.surface_alt}"',
            "",
            "[colors.normal]",
        ]
        for name, color in zip(NORMAL_NAMES, p.ansi[:8], strict=True):
            lines.append(f'{name} = "{color}"')
        lines.append("")
        lines.append("[colors.bright]")
        for name, color in zip(NORMAL_NAMES, p.ansi[8:], strict=True):
            lines.append(f'{name} = "{color}"')
        return "\n".join(lines) + "\n"
