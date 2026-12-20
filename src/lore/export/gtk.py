"""GTK CSS export."""

from __future__ import annotations

from lore.color.palette import Palette
from lore.export.base import header_line


class GtkExporter:
    """Writes @define-color entries for GTK 4 / libadwaita."""

    name = "gtk"
    filename = "lore.gtk.css"

    def render(self, palette: Palette) -> str:
        """Return the CSS text."""
        p = palette
        entries = {
            "theme_bg_color": p.bg,
            "theme_fg_color": p.fg,
            "theme_base_color": p.surface,
            "theme_text_color": p.fg,
            "theme_selected_bg_color": p.accent,
            "theme_selected_fg_color": p.bg,
            "accent_color": p.accent,
            "accent_bg_color": p.accent,
            "accent_fg_color": p.bg,
            "borders": p.border,
            "insensitive_fg_color": p.fg_muted,
            "window_bg_color": p.bg,
            "window_fg_color": p.fg,
            "view_bg_color": p.surface,
            "view_fg_color": p.fg,
            "headerbar_bg_color": p.surface_alt,
            "headerbar_fg_color": p.fg,
            "card_bg_color": p.surface,
            "popover_bg_color": p.surface_alt,
            "error_color": p.danger,
            "warning_color": p.warn,
            "success_color": p.ok,
        }
        lines = ["/*", f"  {header_line(p)}", "*/"]
        for name, color in entries.items():
            lines.append(f"@define-color {name} {color};")
        return "\n".join(lines) + "\n"
