"""Deterministic random streams derived from a seed and labels."""

from __future__ import annotations

import hashlib

import numpy as np


def derive(seed: int, *labels: str | int) -> np.random.Generator:
    """Return a deterministic, independent generator for (seed, labels)."""
    text = f"{seed}|" + "|".join(str(label) for label in labels)
    digest = hashlib.blake2b(text.encode("utf-8"), digest_size=8).digest()
    state = int.from_bytes(digest, "big")
    return np.random.Generator(np.random.PCG64(state))
