"""Windows Terminal scheme export."""

from __future__ import annotations

import json

from lore.color.palette import Palette
from lore.export.base import NO_NETWORK_SENTENCE

WT_ANSI = (
    "black",
    "red",
    "green",
    "yellow",
    "blue",
    "purple",
    "cyan",
    "white",
    "brightBlack",
    "brightRed",
    "brightGreen",
    "brightYellow",
    "brightBlue",
    "brightPurple",
    "brightCyan",
    "brightWhite",
)


class WindowsTerminalExporter:
    """Writes a Windows Terminal color scheme object."""

    name = "windows-terminal"
    filename = "lore.wt.json"

    def render(self, palette: Palette) -> str:
        """Return the JSON scheme text."""
        p = palette
        scheme: dict[str, str] = {
            "name": "Lore",
            "background": p.bg,
            "foreground": p.fg,
            "cursorColor": p.accent,
            "selectionBackground": p.surface_alt,
        }
        for index, name in enumerate(WT_ANSI):
            scheme[name] = p.ansi[index]
        payload = {
            "_lore": f"Paste into the schemes array in settings.json. {NO_NETWORK_SENTENCE}",
            "scheme": scheme,
        }
        return json.dumps(payload, indent=2) + "\n"
