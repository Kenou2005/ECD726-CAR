"""Command gating independent of ROS and hardware, using monotonic seconds."""

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Output:
    """Release uses zero motor current; speed uses electrical RPM."""

    mode: str
    erpm: float = 0.0


class DriveGuard:
    """Start disarmed, discard old commands, and latch watchdog failures."""

    def __init__(self, max_erpm=0.0, max_reverse_erpm=0.0,
                 command_timeout=0.5, telemetry_timeout=1.0,
                 require_telemetry=True):
        values = (max_erpm, max_reverse_erpm, command_timeout, telemetry_timeout)
        if not all(math.isfinite(v) for v in values):
            raise ValueError('Limits and timeouts must be finite')
        if max_erpm < 0 or max_reverse_erpm < 0:
            raise ValueError('ERPM limits must be nonnegative')
        if command_timeout <= 0 or telemetry_timeout <= 0:
            raise ValueError('Timeouts must be positive')
        self.max_erpm = max_erpm
        self.max_reverse_erpm = max_reverse_erpm
        self.command_timeout = command_timeout
        self.telemetry_timeout = telemetry_timeout
        self.require_telemetry = require_telemetry
        self.armed = False
        self.stop_input = False
        self.stop_latched = False
        self.reason = 'disabled'
        self.command_time = None
        self.arm_time = None
        self.telemetry_time = None
        self.fault_code = 0
        self.target_erpm = 0.0

    def disarm(self, reason='disabled'):
        self.armed = False
        self.command_time = None
        self.arm_time = None
        self.target_erpm = 0.0
        self.reason = reason

    def telemetry_ready(self, now):
        if not self.require_telemetry:
            return True
        if self.telemetry_time is None or self.fault_code != 0:
            return False
        return 0 <= now - self.telemetry_time < self.telemetry_timeout

    def telemetry(self, now, fault_code):
        # A late packet must not conceal a watchdog gap before the next timer.
        self.output(now)
        self.telemetry_time = now
        self.fault_code = fault_code
        if fault_code:
            self.disarm('controller_fault')

    def set_stop(self, active):
        self.stop_input = active
        if active:
            self.stop_latched = True
            self.disarm('stop_latched')

    def reset_stop(self):
        if self.stop_input:
            return False, 'Stop input is still active'
        self.stop_latched = False
        self.disarm()
        return True, 'Stop reset; drive remains disabled'

    def enable(self, now):
        # Repeated enable requests cannot keep the command watchdog alive.
        self.output(now)
        if self.stop_latched:
            return False, 'Reset the latched stop first'
        if self.max_erpm == 0 and self.max_reverse_erpm == 0:
            return False, 'Set a tested ERPM limit before enabling'
        if not self.telemetry_ready(now):
            return False, 'Fresh, fault-free controller telemetry is required'
        if not self.armed:
            self.armed = True
            self.arm_time = now
            self.command_time = None
            self.target_erpm = 0.0
            self.reason = 'waiting_for_command'
        return True, 'Enabled; send a fresh command before the timeout'

    def command(self, erpm, now):
        self.output(now)
        if not math.isfinite(erpm):
            self.disarm('invalid_command')
            return False
        if not self.armed:
            return False
        self.target_erpm = max(-self.max_reverse_erpm, min(self.max_erpm, erpm))
        self.command_time = now
        self.reason = 'enabled'
        return True

    def output(self, now):
        if not self.armed:
            return Output('release')
        if not self.telemetry_ready(now):
            self.disarm('telemetry_lost')
            return Output('release')
        last_command = self.arm_time if self.command_time is None else self.command_time
        if not 0 <= now - last_command < self.command_timeout:
            self.disarm('command_timeout')
            return Output('release')
        if self.command_time is None or self.target_erpm == 0:
            return Output('release')
        return Output('speed', self.target_erpm)
