"""Determinism and independence of derived random streams."""

from __future__ import annotations

import numpy as np

from lore.rng import derive


def test_same_seed_and_labels_give_same_stream() -> None:
    a = derive(7, "moss", "seeds").random(32)
    b = derive(7, "moss", "seeds").random(32)
    assert np.array_equal(a, b)


def test_different_labels_give_different_streams() -> None:
    a = derive(7, "moss", "seeds").random(64)
    b = derive(7, "moss", "fur").random(64)
    c = derive(8, "moss", "seeds").random(64)
    assert not np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_label_order_and_types_matter() -> None:
    a = derive(1, "crack", 3).random(16)
    b = derive(1, 3, "crack").random(16)
    c = derive(1, "crack", "3").random(16)
    assert not np.array_equal(a, b)
    assert np.array_equal(a, c)


def test_streams_are_statistically_independent() -> None:
    a = derive(42, "left").random(20_000)
    b = derive(42, "right").random(20_000)
    corr = float(np.corrcoef(a, b)[0, 1])
    assert abs(corr) < 0.05
    assert abs(float(a.mean()) - 0.5) < 0.02
    assert abs(float(b.mean()) - 0.5) < 0.02


def test_uniform_range() -> None:
    values = derive(3, "range").random(1000)
    assert float(values.min()) >= 0.0
    assert float(values.max()) < 1.0
