"""CSS custom-properties export."""

from __future__ import annotations

from lore.color.palette import Palette
from lore.export.base import header_line

FIELDS = (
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
)


class CssExporter:
    """Writes :root custom properties for every palette field."""

    name = "css"
    filename = "lore.css"

    def render(self, palette: Palette) -> str:
        """Return the CSS text."""
        lines = [
            "/*",
            f"  {header_line(palette)}",
            f"  Mode: {palette.mode}. This palette is neutral to prefers-color-scheme:",
            "  import it only for the mode you exported (dark or light).",
            "*/",
            ":root {",
        ]
        for field in FIELDS:
            variable = "--lore-" + field.replace("_", "-")
            lines.append(f"  {variable}: {getattr(palette, field)};")
        for index, color in enumerate(palette.ansi):
            lines.append(f"  --lore-ansi-{index}: {color};")
        lines.append("}")
        return "\n".join(lines) + "\n"
