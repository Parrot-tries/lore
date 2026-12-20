"""JSON palette export."""

from __future__ import annotations

import json

from lore import __version__
from lore.color.palette import Palette
from lore.export.base import NO_NETWORK_SENTENCE


class JsonExporter:
    """Writes all palette fields, 16 ANSI colors and metadata as JSON."""

    name = "json"
    filename = "lore-palette.json"

    def render(self, palette: Palette) -> str:
        """Return the JSON document text."""
        payload = palette.as_dict()
        payload["meta"] = {
            "version": __version__,
            "as_of": palette.as_of,
            "hue": round(float(palette.hue), 2),
            "mode": palette.mode,
            "note": NO_NETWORK_SENTENCE,
        }
        return json.dumps(payload, indent=2) + "\n"
