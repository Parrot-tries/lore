"""Grid stamping, packing and numeric helpers."""

from __future__ import annotations

import numpy as np

from lore.model.grids import (
    GRID_H,
    GRID_W,
    empty_grid,
    gaussian_blur,
    pack,
    stamp_point,
    stamp_segment,
    to_cell,
    unpack,
)


def test_empty_grid_shape_and_dtype() -> None:
    grid = empty_grid()
    assert grid.shape == (GRID_H, GRID_W)
    assert grid.dtype == np.uint32
    assert int(grid.sum()) == 0


def test_to_cell_clamps() -> None:
    assert to_cell(0.0, 0.0) == (0, 0)
    assert to_cell(1.0, 1.0) == (GRID_W - 1, GRID_H - 1)
    assert to_cell(-5.0, 99.0) == (0, GRID_H - 1)
    cx, cy = to_cell(0.5, 0.5)
    assert cx == GRID_W // 2
    assert cy == GRID_H // 2


def test_stamp_point_increments() -> None:
    grid = empty_grid()
    stamp_point(grid, 0.5, 0.5)
    stamp_point(grid, 0.5, 0.5, 4)
    cx, cy = to_cell(0.5, 0.5)
    assert int(grid[cy, cx]) == 5


def test_stamp_segment_excludes_start_and_counts_cells() -> None:
    grid = empty_grid()
    stamp_segment(grid, 0.1, 0.5, 0.3, 0.5)
    x0, y0 = to_cell(0.1, 0.5)
    x1, y1 = to_cell(0.3, 0.5)
    assert int(grid[y0, x0]) == 0
    assert int(grid[y1, x1]) == 1
    assert int(grid.sum()) == x1 - x0


def test_consecutive_segments_do_not_double_count_joints() -> None:
    grid = empty_grid()
    stamp_segment(grid, 0.1, 0.1, 0.5, 0.5)
    stamp_segment(grid, 0.5, 0.5, 0.9, 0.9)
    joint_x, joint_y = to_cell(0.5, 0.5)
    assert int(grid[joint_y, joint_x]) == 1


def test_diagonal_segment_and_zero_length() -> None:
    grid = empty_grid()
    stamp_segment(grid, 0.2, 0.6, 0.2, 0.6)
    assert int(grid.sum()) == 0
    stamp_segment(grid, 0.2, 0.2, 0.8, 0.8)
    assert int(grid.sum()) > 0


def test_pack_unpack_roundtrip() -> None:
    grid = np.arange(GRID_H * GRID_W, dtype=np.uint32).reshape(GRID_H, GRID_W)
    blob = pack(grid)
    assert isinstance(blob, bytes)
    restored = unpack(blob)
    assert restored.dtype == np.uint32
    assert np.array_equal(restored, grid)


def test_pack_unpack_custom_size() -> None:
    small = np.array([[1, 2, 3], [4, 5, 6]], dtype=np.uint32)
    restored = unpack(pack(small), 3, 2)
    assert np.array_equal(restored, small)


def test_unpack_size_mismatch_raises() -> None:
    blob = pack(np.zeros((2, 2), dtype=np.uint32))
    try:
        unpack(blob, 3, 3)
    except ValueError as exc:
        assert "cells" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ValueError")


def test_gaussian_blur_preserves_constant_and_mean() -> None:
    const = np.full((32, 40), 0.37, dtype=np.float32)
    blurred = gaussian_blur(const, 1.5)
    assert np.allclose(blurred, 0.37, atol=1e-4)
    rng = np.random.default_rng(3)
    noise = rng.random((48, 64), dtype=np.float32)
    for sigma in (0.6, 1.2, 3.0, 5.0):
        smooth = gaussian_blur(noise, sigma)
        assert smooth.shape == noise.shape
        assert abs(float(smooth.mean()) - float(noise.mean())) < 0.02
        assert float(smooth.std()) < float(noise.std())


def test_gaussian_blur_large_sigma_downsample_path() -> None:
    rng = np.random.default_rng(5)
    noise = rng.random((160, 220), dtype=np.float32)
    smooth = gaussian_blur(noise, 45.0)
    assert smooth.shape == noise.shape
    assert float(smooth.std()) < float(noise.std()) * 0.2


def test_gaussian_blur_edge_cases() -> None:
    arr = np.ones((4, 5), dtype=np.float32)
    assert np.array_equal(gaussian_blur(arr, 0.0), arr)
    tiny = gaussian_blur(np.ones((1, 5), dtype=np.float32), 2.0)
    assert tiny.shape == (1, 5)
    try:
        gaussian_blur(np.ones(5, dtype=np.float32), 1.0)
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("expected ValueError for 1D input")
