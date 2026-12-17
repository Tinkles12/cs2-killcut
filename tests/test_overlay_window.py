from __future__ import annotations

import pytest

from killcut.render import overlay_window


def test_overlay_window_brackets_the_kills() -> None:
    item = {"kills": [{"tick": 1000}, {"tick": 1100}]}
    window = overlay_window(item, 744, 10.0, tickrate=64.0, speed=1.0)
    assert window is not None
    start, end = window
    assert start == pytest.approx(2.75)
    assert end == pytest.approx((1100 - 744) / 64 + 1.8)


def test_overlay_window_scales_with_slow_motion() -> None:
    item = {"kills": [{"tick": 1000}]}
    window = overlay_window(item, 744, 12.0, tickrate=64.0, speed=0.5)
    assert window is not None
    start, end = window
    assert start == pytest.approx(6.75)
    assert end == pytest.approx((1000 - 744) / 64 / 0.5 + 1.8)


def test_overlay_window_requires_kills() -> None:
    assert overlay_window({}, 0, 6.0, tickrate=64.0, speed=1.0) is None
