"""VS Code settings snippet export."""

from __future__ import annotations

import json

from lore.color.palette import Palette
from lore.export.base import ANSI_ORDER, NO_NETWORK_SENTENCE


class VSCodeExporter:
    """Writes a merge-ready workbench.colorCustomizations snippet."""

    name = "vscode"
    filename = "lore.vscode-settings.json"

    def render(self, palette: Palette) -> str:
        """Return the JSON snippet text."""
        p = palette
        workbench = {
            "editor.background": p.bg,
            "editor.foreground": p.fg,
            "editorLineNumber.foreground": p.fg_muted,
            "editorCursor.foreground": p.accent,
            "focusBorder": p.accent,
            "sideBar.background": p.surface,
            "sideBar.foreground": p.fg_muted,
            "activityBar.background": p.surface_alt,
            "activityBar.foreground": p.fg,
            "statusBar.background": p.surface_alt,
            "statusBar.foreground": p.fg,
            "titleBar.activeBackground": p.surface_alt,
            "titleBar.activeForeground": p.fg,
            "panel.background": p.surface,
            "panel.border": p.border,
            "tab.activeBackground": p.bg,
            "tab.inactiveBackground": p.surface,
            "tab.activeForeground": p.fg,
            "tab.inactiveForeground": p.fg_muted,
            "button.background": p.accent,
            "button.foreground": p.bg,
            "list.activeSelectionBackground": p.surface_alt,
            "list.highlightForeground": p.accent,
            "scrollbarSlider.background": p.border,
            "editorError.foreground": p.danger,
            "editorWarning.foreground": p.warn,
            "editorInfo.foreground": p.info,
            "terminal.background": p.bg,
            "terminal.foreground": p.fg,
            "terminalCursor.foreground": p.accent,
            "gitDecoration.addedResourceForeground": p.ok,
            "gitDecoration.deletedResourceForeground": p.danger,
        }
        for index, name in enumerate(ANSI_ORDER):
            workbench[f"terminal.ansi{name}"] = p.ansi[index]
        tokens = {
            "comments": p.fg_muted,
            "strings": p.ok,
            "keywords": p.accent,
            "numbers": p.warn,
            "functions": p.accent2,
            "types": p.accent3,
        }
        payload = {
            "_lore": f"Lore {p.as_of} ({p.mode}). {NO_NETWORK_SENTENCE}",
            "workbench.colorCustomizations": workbench,
            "editor.tokenColorCustomizations": tokens,
        }
        return json.dumps(payload, indent=2) + "\n"
