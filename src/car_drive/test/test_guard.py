"""Behavioral checks for command loss, fault recovery, and motor gating."""

import math

import pytest

from car_drive.guard import DriveGuard


def ready_guard(**kwargs):
    guard = DriveGuard(max_erpm=1000.0, **kwargs)
    guard.telemetry(10.0, 0)
    assert guard.enable(10.0)[0]
    return guard


def test_startup_and_enable_discard_previous_commands():
    guard = DriveGuard(max_erpm=1000.0)
    assert not guard.command(500.0, 10.0)
    assert not guard.enable(10.0)[0]
    guard.telemetry(10.1, 0)
    assert guard.enable(10.1)[0]
    assert guard.output(10.2).mode == 'release'
    assert guard.command(500.0, 10.2)
    assert guard.output(10.3).erpm == 500.0
    guard.disarm()
    assert guard.enable(10.3)[0]
    assert guard.output(10.3).mode == 'release'


def test_default_limits_prevent_enable_even_in_preview():
    guard = DriveGuard(require_telemetry=False)
    assert not guard.enable(10.0)[0]
    assert guard.output(10.0).mode == 'release'


def test_forward_clamping_reverse_disabled_and_zero_release():
    guard = ready_guard()
    assert guard.command(5000.0, 10.1)
    assert guard.output(10.1).erpm == 1000.0
    assert guard.command(-100.0, 10.2)
    assert guard.output(10.2).mode == 'release'
    assert guard.command(0.0, 10.3)
    assert guard.output(10.3).mode == 'release'


def test_explicit_reverse_limit():
    guard = ready_guard(max_reverse_erpm=200.0)
    guard.command(-500.0, 10.1)
    assert guard.output(10.1).erpm == -200.0


@pytest.mark.parametrize('bad', [math.nan, math.inf, -math.inf])
def test_invalid_input_latches_disabled(bad):
    guard = ready_guard()
    guard.command(500.0, 10.1)
    assert not guard.command(bad, 10.2)
    assert not guard.armed
    assert guard.reason == 'invalid_command'
    assert guard.output(10.2).mode == 'release'
    assert not guard.command(500.0, 10.3)


def test_missing_first_command_times_out():
    guard = ready_guard()
    assert guard.output(10.5).mode == 'release'
    assert not guard.armed
    assert guard.reason == 'command_timeout'


def test_timeout_cannot_be_hidden_by_a_late_command():
    guard = ready_guard()
    guard.command(500.0, 10.0)
    # No timer invocation between samples: the incoming callback must expire it.
    assert not guard.command(600.0, 10.5)
    assert guard.reason == 'command_timeout'
    assert guard.enable(10.6)[0]
    assert guard.output(10.6).mode == 'release'
    assert guard.command(600.0, 10.7)
    assert guard.output(10.7).erpm == 600.0


def test_enable_while_armed_does_not_extend_watchdog():
    guard = ready_guard()
    assert guard.enable(10.4)[0]
    guard.output(10.5)
    assert not guard.armed


def test_telemetry_loss_releases_current_and_requires_reenable():
    guard = ready_guard(command_timeout=2.0)
    guard.command(500.0, 10.1)
    assert guard.output(10.9).mode == 'speed'
    assert guard.output(11.0).mode == 'release'
    assert guard.reason == 'telemetry_lost'
    guard.telemetry(11.1, 0)
    assert not guard.command(500.0, 11.2)
    assert guard.enable(11.2)[0]


def test_late_telemetry_cannot_hide_gap_before_timer():
    guard = ready_guard(command_timeout=2.0)
    guard.command(500.0, 10.1)
    guard.telemetry(11.0, 0)
    assert not guard.armed
    assert guard.reason == 'telemetry_lost'


def test_controller_fault_does_not_automatically_resume():
    guard = ready_guard()
    guard.command(500.0, 10.1)
    guard.telemetry(10.2, 4)
    assert guard.output(10.2).mode == 'release'
    assert guard.reason == 'controller_fault'
    assert not guard.enable(10.2)[0]
    guard.telemetry(10.3, 0)
    assert not guard.armed
    assert guard.enable(10.4)[0]
    assert guard.output(10.4).mode == 'release'


def test_stop_is_latched_until_reset_and_does_not_resume_old_command():
    guard = ready_guard()
    guard.command(500.0, 10.1)
    guard.set_stop(True)
    assert guard.output(10.2).mode == 'release'
    assert not guard.enable(10.2)[0]
    assert not guard.reset_stop()[0]
    guard.set_stop(False)
    assert not guard.enable(10.3)[0]
    assert guard.reset_stop()[0]
    assert not guard.armed
    assert guard.enable(10.4)[0]
    assert guard.output(10.4).mode == 'release'


@pytest.mark.parametrize('kwargs', [
    {'max_erpm': -1.0}, {'max_reverse_erpm': -1.0},
    {'max_erpm': math.nan}, {'max_reverse_erpm': math.inf},
    {'command_timeout': 0.0}, {'command_timeout': -1.0},
    {'telemetry_timeout': 0.0}, {'telemetry_timeout': math.inf},
])
def test_invalid_configuration_rejected(kwargs):
    with pytest.raises(ValueError):
        DriveGuard(**kwargs)
