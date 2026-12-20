"""Theme exporter registry."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from lore.color.palette import Palette
from lore.export.alacritty import AlacrittyExporter
from lore.export.base import Exporter, atomic_write
from lore.export.css import CssExporter
from lore.export.gtk import GtkExporter
from lore.export.jsonexp import JsonExporter
from lore.export.kitty import KittyExporter
from lore.export.terminal import TerminalExporter
from lore.export.vscode import VSCodeExporter
from lore.export.windows_terminal import WindowsTerminalExporter
from lore.export.xresources import XresourcesExporter

EXPORTERS: dict[str, Exporter] = {
    exporter.name: exporter
    for exporter in (
        JsonExporter(),
        CssExporter(),
        VSCodeExporter(),
        TerminalExporter(),
        AlacrittyExporter(),
        KittyExporter(),
        GtkExporter(),
        WindowsTerminalExporter(),
        XresourcesExporter(),
    )
}


def resolve_targets(targets: Iterable[str]) -> list[str]:
    """Expand 'all' and validate target names, keeping order and removing duplicates."""
    resolved: list[str] = []
    for target in targets:
        names = list(EXPORTERS) if target == "all" else [target]
        for name in names:
            if name not in EXPORTERS:
                raise ValueError(f"unknown export target: {name!r}")
            if name not in resolved:
                resolved.append(name)
    return resolved


def export_all(palette: Palette, out_dir: Path | str, targets: Iterable[str]) -> list[Path]:
    """Write all requested exports atomically inside out_dir."""
    directory = Path(out_dir).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name in resolve_targets(targets):
        exporter = EXPORTERS[name]
        content = exporter.render(palette)
        target = (directory / exporter.filename).resolve()
        if target.parent != directory:
            raise ValueError(f"export target escapes the export directory: {exporter.filename}")
        atomic_write(target, content)
        written.append(target)
    return written


__all__ = ["EXPORTERS", "Exporter", "export_all", "resolve_targets"]
