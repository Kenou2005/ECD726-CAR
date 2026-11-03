"""Steering bounds, startup gating and failure centering without hardware."""
import math

import pytest

from car_drive.steering_guard import SteeringGuard


def ready(**kwargs):
    guard = SteeringGuard(calibrated=True, require_telemetry=False, **kwargs)
    assert guard.enable(0)[0]
    return guard


def test_no_startup_output_or_uncalibrated_enable():
    guard = SteeringGuard(require_telemetry=False)
    assert guard.position(0) is None
    assert not guard.enable(0)[0]
    assert not guard.command(1, .1)
    assert guard.position(.1) is None


@pytest.mark.parametrize('left,right', [(.45, .55), (.55, .45), (0.0, 1.0), (1.0, 0.0)])
def test_maps_center_left_right_and_clamps_both_orientations(left, right):
    guard = ready(left=left, right=right)
    assert guard.position(0) == .5
    for command, expected in [(0, .5), (2, left), (-2, right),
                              (.5, (.5 + left) / 2), (-.5, (.5 + right) / 2)]:
        assert guard.command(command, .1)
        assert guard.position(.1) == pytest.approx(expected)


def test_timeout_centers_and_late_command_cannot_resume():
    guard = ready()
    guard.command(1, .1)
    assert guard.position(.1) == .45
    assert not guard.command(-1, .6)
    assert not guard.armed
    assert guard.position(.6) == .5
    assert guard.enable(.7)[0]
    assert guard.position(.7) == .5


@pytest.mark.parametrize('value', [math.nan, math.inf, -math.inf])
def test_invalid_command_centers_and_disables(value):
    guard = ready()
    guard.command(1, .1)
    assert not guard.command(value, .2)
    assert guard.position(.2) == .5
    assert not guard.armed


def test_telemetry_fault_gap_and_stop_center():
    guard = SteeringGuard(calibrated=True, telemetry_timeout=.2)
    assert not guard.enable(0)[0]
    guard.telemetry(0, 0)
    assert guard.enable(0)[0]
    guard.command(1, .05)
    guard.telemetry(.3, 0)
    assert not guard.armed and guard.position(.3) == .5
    assert guard.enable(.3)[0]
    guard.command(1, .31)
    guard.telemetry(.32, 4)
    assert not guard.armed and guard.position(.32) == .5
    guard.telemetry(.33, 0)
    assert guard.enable(.33)[0]
    guard.set_stop(True)
    assert guard.position(.34) == .5
    assert not guard.reset_stop()[0]
    guard.set_stop(False)
    assert not guard.enable(.35)[0]
    assert guard.reset_stop()[0]
    assert not guard.armed


@pytest.mark.parametrize('kwargs', [
    {'center': math.nan}, {'left': -.1}, {'right': 1.1},
    {'left': .5}, {'left': .6, 'right': .7}, {'command_timeout': 0},
])
def test_rejects_bad_calibration_and_timeouts(kwargs):
    with pytest.raises(ValueError):
        SteeringGuard(**kwargs)
