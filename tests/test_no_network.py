"""R1 gate: no networking capability and no URL literals anywhere in src/lore."""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "lore"
FORBIDDEN_MODULES = {
    "socket",
    "ssl",
    "http",
    "urllib",
    "requests",
    "httpx",
    "aiohttp",
    "ftplib",
    "smtplib",
    "xmlrpc",
    "webbrowser",
    "telnetlib",
}
DYNAMIC_IMPORTERS = {"__import__", "import_module"}


def source_files() -> list[Path]:
    """Return every Python source file in the package."""
    return sorted(SRC.rglob("*.py"))


def test_source_tree_exists() -> None:
    """The package must contain source files to scan."""
    assert len(source_files()) > 20


def test_no_forbidden_imports() -> None:
    """No module in src/lore may import networking modules."""
    offenders: list[tuple[str, int, str]] = []
    for path in source_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in FORBIDDEN_MODULES:
                        offenders.append((path.name, node.lineno, alias.name))
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.split(".")[0] in FORBIDDEN_MODULES
            ):
                offenders.append((path.name, node.lineno, node.module))
    assert offenders == [], f"forbidden imports: {offenders}"


def test_no_dynamic_forbidden_imports() -> None:
    """No dynamic import call may reference a forbidden module name."""
    offenders: list[tuple[str, int]] = []
    for path in source_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = (
                func.id
                if isinstance(func, ast.Name)
                else (func.attr if isinstance(func, ast.Attribute) else "")
            )
            if name not in DYNAMIC_IMPORTERS or not node.args:
                continue
            first = node.args[0]
            if (
                isinstance(first, ast.Constant)
                and isinstance(first.value, str)
                and first.value.split(".")[0] in FORBIDDEN_MODULES
            ):
                offenders.append((path.name, node.lineno))
    assert offenders == [], f"dynamic forbidden imports: {offenders}"


def test_no_url_string_literals() -> None:
    """Code must not contain string literals that start with a URL scheme."""
    offenders: list[tuple[str, int, str]] = []
    for path in source_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = node.value.strip().lower()
                if text.startswith("http://") or text.startswith("https://"):
                    offenders.append((path.name, node.lineno, text[:60]))
    assert offenders == [], f"URL literals in code: {offenders}"
