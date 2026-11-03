import math

import pytest

from car_drive.manual_input import ManualInput


def test_disabled_start_and_fresh_enable_discards_old_input():
    guard = ManualInput()
    assert not guard.command(1, 1, 0)
    assert guard.output(0) == (0, 0)
    assert guard.enable(.1)
    assert guard.output(.1) == (0, 0)
    guard.command(1, 1, .2)
    guard.disable()
    assert not guard.command(1, 1, .3)
    assert guard.enable(.4)
    assert guard.output(.4) == (0, 0)


def test_clips_normalized_input_and_reverse_is_off_by_default():
    guard = ManualInput()
    guard.enable(0)
    guard.command(3, -3, .1)
    assert guard.output(.1) == (1000, -1)
    guard.command(-1, 0, .2)
    assert guard.output(.2) == (0, 0)


def test_forward_reverse_caps_and_release_with_reverse_enabled():
    guard = ManualInput(max_erpm=1000, max_reverse_erpm=500)
    guard.enable(0)
    guard.command(1, 0, .1)
    assert guard.output(.1) == (1000, 0)
    guard.command(0, 0, .2)
    assert guard.output(.2) == (0, 0) and guard.enabled
    guard.command(-1, 0, .3)
    assert guard.output(.3) == (-500, 0)
    guard.command(0, 0, .4)
    assert guard.output(.5) == (0, 0) and guard.enabled


def test_shared_slider_limit_never_expands_session_caps_or_enables_drive():
    guard = ManualInput(max_erpm=20000, max_reverse_erpm=20000)
    assert guard.set_speed_limit(750)[0]
    assert not guard.enabled
    guard.enable(0)
    guard.command(1, 0, .1)
    assert guard.output(.1) == (750, 0)
    assert not guard.set_speed_limit(20000)[0]  # Throttle must be released.
    assert guard.output(.2) == (750, 0)
    guard.command(0, 0, .2)
    assert guard.set_speed_limit(20000)[0]
    guard.command(-1, 0, .3)
    assert guard.output(.3) == (-20000, 0)
    guard.command(0, 0, .4)
    assert guard.set_speed_limit(0)[0]
    guard.command(1, 0, .5)
    assert guard.output(.5) == (0, 0)


@pytest.mark.parametrize('value', [-1, 20001, math.nan, math.inf, -math.inf])
def test_invalid_slider_limit_disables_and_releases(value):
    guard = ManualInput(max_erpm=20000, max_reverse_erpm=20000)
    guard.enable(0)
    guard.command(.5, 0, .1)
    assert not guard.set_speed_limit(value)[0]
    assert not guard.enabled and guard.speed_limit == 0
    assert guard.output(.1) == (0, 0)


def test_slider_does_not_renew_the_input_watchdog():
    guard = ManualInput()
    guard.enable(0)
    assert guard.set_speed_limit(250)[0]
    assert guard.output(15.1) == (0, 0)
    assert not guard.enabled and guard.reason == 'idle_timeout'


def test_release_stops_immediately_and_idle_does_not_require_continuous_packets():
    guard = ManualInput()
    guard.enable(0)
    guard.command(.25, .5, .1)
    assert guard.output(.2) == (250, .5)
    guard.command(0, 0, .2)
    assert guard.output(.3) == (0, 0)
    assert guard.enabled
    assert guard.output(15.2) == (0, 0)
    assert not guard.enabled


def test_lost_active_input_disables_and_a_late_packet_cannot_resume():
    guard = ManualInput()
    guard.enable(0)
    guard.command(.5, 0, .1)
    assert not guard.command(.5, 0, .41)
    assert not guard.enabled and guard.reason == 'input_timeout'
    assert guard.output(.41) == (0, 0)


@pytest.mark.parametrize('bad', [math.nan, math.inf, -math.inf])
def test_invalid_input_cancels_all_motion(bad):
    guard = ManualInput()
    guard.enable(0)
    guard.command(.5, .5, .1)
    assert not guard.command(bad, 0, .2)
    assert guard.output(.2) == (0, 0)
    assert not guard.enabled


def test_unsupported_axis_and_stop_block_enable():
    guard = ManualInput()
    guard.enable(0)
    assert not guard.command(.5, 0, .1, other_axes=(1, 0, 0, 0))
    assert not guard.enabled
    guard.stop_latched = True
    assert not guard.enable(.2)


@pytest.mark.parametrize('kwargs', [
    {'max_erpm': math.nan}, {'max_erpm': -1},
    {'input_timeout': 0}, {'idle_timeout': .2},
])
def test_rejects_invalid_limits(kwargs):
    with pytest.raises(ValueError):
        ManualInput(**kwargs)
