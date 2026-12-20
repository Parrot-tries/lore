# Contributing

Thanks for helping. Lore is small on purpose; keep changes boring and tested.

## Setup

```sh
git clone <your fork>
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"     # add ,collect to try real collectors locally
make check                  # ruff check, ruff format --check, mypy, pytest --cov
```

No `make`? Run the commands from the `Makefile` directly with `python -m`:
`python -m ruff check src tests`, `python -m ruff format --check src tests`,
`python -m mypy src/lore`, `python -m pytest --cov=lore`.

## Privacy contract (do not break)

These rules are enforced by tests in `tests/test_no_network.py`, `tests/test_no_keyboard.py`
and `tests/test_privacy.py`, and run in the `privacy-gates` CI job:

1. No networking module and no URL string literal in `src/`.
2. No key-event API or key-device reference in `src/`. The mouse collector uses
   `pynput.mouse` only.
3. Never store or log window titles, file names, URLs, clipboard, screenshots, process names,
   usernames, hostnames or raw pointer coordinates.
4. New stored fields need a row in `docs/PRIVACY.md` and a reason.

## Commit style

Conventional Commits: `feat:`, `fix:`, `docs:`, `test:`, `chore:`, `ci:`. One sentence that
says why, not a list of files.

## Recipe: add a surface (10 lines)

1. Add `_yourstyle(shape, px, rng, base) -> (rgb, height)` in `src/lore/render/surfaces.py`
   returning float32 arrays in a sensible brightness range.
2. Add the branch to `make_surface`, and the name to `STYLES` in that file and in
   `config.py`.
3. Add the name to the `render.style` test in `tests/test_render_invariants.py` (lightness
   range for both modes) and to `DEFAULT_TOML`'s comment.
4. Run `make check` and render one wallpaper with `--style yourstyle` to eyeball it.

## Recipe: add an exporter (10 lines)

1. Create `src/lore/export/yourformat.py` with a class that has `name`, `filename` and
   `render(self, palette) -> str`.
2. Begin with `header_comment(palette)` (or the no-network sentence in metadata).
3. Register it in `EXPORTERS` in `src/lore/export/__init__.py` and add its name to
   `EXPORT_TARGETS` in `config.py`.
4. Add a structural check in `tests/test_exporters.py` and usage notes in `docs/THEMES.md`.

## Recipe: add a collector

See "How to add a collector" in `docs/ARCHITECTURE.md`. Tests must use fakes only: no test
may touch the real home directory, display or input devices. The autouse fixture in
`tests/conftest.py` points `LORE_HOME` at a temporary directory.

## Docs

Update the relevant file in `docs/` and `CHANGELOG.md` under "Unreleased". Report measured
numbers only; label anything you did not run as untested.

By contributing you agree to follow `CODE_OF_CONDUCT.md`.
