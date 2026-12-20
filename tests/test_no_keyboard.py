"""R2 gate: no key-event APIs anywhere in src/lore."""

from __future__ import annotations

from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "lore"
FORBIDDEN_TOKENS = (
    "pynput." + "keyboard",
    "key" + "board",
    "ev" + "dev",
    "GetAsync" + "KeyState",
    "CGEvent" + "Tap",
    "XRe" + "cord",
)


def test_no_key_event_references() -> None:
    """The package must not mention or use any key-event API."""
    offenders: list[tuple[str, str]] = []
    for path in sorted(SRC.rglob("*.py")):
        text = path.read_text(encoding="utf-8").lower()
        for token in FORBIDDEN_TOKENS:
            if token.lower() in text:
                offenders.append((path.name, token))
    assert offenders == [], f"key-event references found: {offenders}"


def test_mouse_collector_imports_only_mouse() -> None:
    """The mouse collector must reference the pynput mouse module only."""
    source = (SRC / "collect" / "mouse.py").read_text(encoding="utf-8")
    assert "pynput" in source
    assert "pynput.mouse" in source
    assert "import keyboard" not in source
