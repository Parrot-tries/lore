"""Terminal swatch export and ANSI truecolor preview."""

from __future__ import annotations

from lore.color.oklab import hex_to_rgb
from lore.color.palette import ANSI_NAMES, Palette

SWATCH = "  "
RESET = "\x1b[0m"


def ansi_preview(palette: Palette) -> str:
    """Return a two-line truecolor ANSI preview of the 16 ANSI colors."""
    blocks: list[str] = []
    hexes: list[str] = []
    for color in palette.ansi:
        r, g, b = (int(round(float(c) * 255)) for c in hex_to_rgb(color))
        blocks.append(f"\x1b[48;2;{r};{g};{b}m{SWATCH}{RESET}")
        hexes.append(color)
    return "".join(blocks) + "\n" + " ".join(hexes)


class TerminalExporter:
    """Writes ANSI truecolor swatches and the 16 hex values as text."""

    name = "terminal"
    filename = "lore.ansi.txt"

    def render(self, palette: Palette) -> str:
        """Return the swatch file text."""
        from lore.export.base import header_comment

        lines = [
            header_comment(palette),
            f"# Mode: {palette.mode}, signature hue: {palette.hue:.1f}",
            "# 16 ANSI colors: swatch followed by hex value",
        ]
        for name, color in zip(ANSI_NAMES, palette.ansi, strict=True):
            r, g, b = (int(round(float(c) * 255)) for c in hex_to_rgb(color))
            lines.append(f"\x1b[48;2;{r};{g};{b}m{SWATCH}{RESET} {name:<15} {color}")
        lines.append("")
        lines.append("# hex list")
        lines.extend(palette.ansi)
        return "\n".join(lines) + "\n"
