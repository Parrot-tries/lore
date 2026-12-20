## What and why

One paragraph: what changes and the reason for the change.

## Checklist

- [ ] `make check` passes (or the four `python -m` commands from the Makefile).
- [ ] Privacy contract kept: no networking imports or URL literals in `src/`, no key-event
      references, no new stored personal data. If a stored field was added, `docs/PRIVACY.md`
      has a new row.
- [ ] Determinism kept: all randomness goes through `lore.rng.derive`, no module-level RNG.
- [ ] Tests added or updated for changed logic; collectors tested with fakes only.
- [ ] Docs updated (`docs/`, `CHANGELOG.md` under Unreleased) and any unverified platform
      code is labelled `untested` in `docs/PLATFORMS.md`.
- [ ] Numbers in docs come from measurements on your machine.

## Verification

Commands you ran and what you saw. Screenshots or PNGs only if generated with
`lore demo` data.
