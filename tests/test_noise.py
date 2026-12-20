"""Procedural noise determinism, range and helpers."""

from __future__ import annotations

import numpy as np

from lore.render.noise import (
    fbm,
    gradient_noise,
    periodic1d,
    resize,
    ridged,
    smoothstep,
    value_noise_small,
)
from lore.rng import derive


def test_gradient_noise_deterministic_and_bounded() -> None:
    a = gradient_noise((48, 64), 12.0, derive(1, "g"))
    b = gradient_noise((48, 64), 12.0, derive(1, "g"))
    assert np.array_equal(a, b)
    assert a.shape == (48, 64)
    assert float(a.min()) >= -1.0
    assert float(a.max()) <= 1.0
    assert float(a.std()) > 0.05


def test_gradient_noise_changes_with_seed_and_cell() -> None:
    a = gradient_noise((32, 40), 8.0, derive(1, "g"))
    b = gradient_noise((32, 40), 8.0, derive(2, "g"))
    c = gradient_noise((32, 40), 16.0, derive(1, "g"))
    assert not np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_gradient_noise_tiny_cell_and_odd_shapes() -> None:
    out = gradient_noise((5, 7), 0.01, derive(3, "tiny"))
    assert out.shape == (5, 7)
    assert float(out.min()) >= -1.0
    assert float(out.max()) <= 1.0


def test_fbm_is_deterministic_and_in_range() -> None:
    a = fbm((64, 80), 20.0, 4, derive(5, "f"))
    b = fbm((64, 80), 20.0, 4, derive(5, "f"))
    assert np.array_equal(a, b)
    assert a.shape == (64, 80)
    assert float(a.min()) >= -1.0
    assert float(a.max()) <= 1.0
    assert float(a.std()) > 0.03


def test_fbm_single_octave_and_parameters() -> None:
    one = fbm((32, 32), 8.0, 1, derive(9, "f1"))
    three = fbm((32, 32), 8.0, 3, derive(9, "f1"))
    no_gain = fbm((32, 32), 8.0, 3, derive(9, "f1"), gain=0.0)
    assert not np.array_equal(one, three)
    assert np.array_equal(one, no_gain)
    weird = fbm((16, 16), 100.0, 2, derive(9, "f2"))
    assert weird.shape == (16, 16)


def test_ridged_range_and_determinism() -> None:
    a = ridged((48, 48), 30.0, 3, derive(11, "r"))
    b = ridged((48, 48), 30.0, 3, derive(11, "r"))
    assert np.array_equal(a, b)
    assert float(a.min()) >= 0.0
    assert float(a.max()) <= 1.0
    assert float(a.mean()) > 0.3


def test_value_noise_small() -> None:
    noise = value_noise_small((20, 30), derive(2, "v"))
    assert noise.shape == (20, 30)
    assert float(noise.min()) >= 0.0
    assert float(noise.max()) < 1.0


def test_periodic1d_is_periodic() -> None:
    rng = derive(4, "ring", 0)
    rng2 = derive(4, "ring", 0)
    theta = np.linspace(-np.pi, np.pi, 50, dtype=np.float32)
    first = periodic1d(theta, rng, 3)
    second = periodic1d(theta + np.float32(2.0 * np.pi), rng2, 3)
    assert np.allclose(first, second, atol=1e-4)
    assert float(first.min()) >= -1.0
    assert float(first.max()) <= 1.0
    assert float(first.std()) > 0.1


def test_smoothstep_edges_and_reversed() -> None:
    assert float(smoothstep(0.0, 1.0, 0.0)) == 0.0
    assert float(smoothstep(0.0, 1.0, 1.0)) == 1.0
    assert float(smoothstep(0.0, 1.0, 0.5)) == 0.5
    assert float(smoothstep(0.4, 0.4, 0.4)) == 0.0
    descending = smoothstep(1.0, 0.0, np.array([0.0, 0.5, 1.0], dtype=np.float32))
    assert np.allclose(descending, [1.0, 0.5, 0.0])


def test_resize_shape_and_constant() -> None:
    arr = np.full((10, 12), 0.25, dtype=np.float32)
    out = resize(arr, (60, 40))
    assert out.shape == (40, 60)
    assert np.allclose(out, 0.25, atol=1e-3)
