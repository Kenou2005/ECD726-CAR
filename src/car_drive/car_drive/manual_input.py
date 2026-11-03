"""Normalized button input with a deadman timeout independent of ROS."""
import math


class ManualInput:
    def __init__(self, max_erpm=1000.0, max_reverse_erpm=0.0,
                 input_timeout=.3, idle_timeout=15.0):
        if not all(math.isfinite(v) for v in
                   (max_erpm, max_reverse_erpm, input_timeout, idle_timeout)):
            raise ValueError('Manual limits must be finite')
        if min(max_erpm, max_reverse_erpm) < 0 or not 0 < input_timeout < idle_timeout:
            raise ValueError('Invalid manual limits or timeouts')
        self.max_erpm, self.max_reverse_erpm = max_erpm, max_reverse_erpm
        self.speed_limit = max(max_erpm, max_reverse_erpm)
        self.input_timeout, self.idle_timeout = input_timeout, idle_timeout
        self.enabled = False
        self.reason = 'disabled'
        self.last_input = None
        self.throttle = self.steering = 0.0
        self.stop_latched = False

    def set_speed_limit(self, value):
        """Common directional cap; never expands the read-only session caps.

        Changes do not arm controls or renew command freshness. Reject changes
        while throttle is held so dragging a slider cannot accelerate a motor.
        """
        if not math.isfinite(value) or not 0 <= value <= max(self.max_erpm, self.max_reverse_erpm):
            self.speed_limit = 0.0
            self.disable('invalid_limit')
            return False, 'ERPM limit must be finite and within the session ceiling'
        if self.enabled and self.throttle != 0:
            return False, 'Release the drive arrow before changing the ERPM limit'
        self.speed_limit = float(value)
        return True, 'ERPM limit applied to both directions'

    def disable(self, reason='disabled'):
        self.enabled = False
        self.throttle = self.steering = 0.0
        self.last_input = None
        self.reason = reason

    def enable(self, now):
        if self.stop_latched:
            return False
        self.enabled = True
        self.last_input = now
        self.throttle = self.steering = 0.0
        self.reason = 'ready'
        return True

    def command(self, throttle, steering, now, other_axes=()):
        self.output(now)
        if (not all(math.isfinite(v) for v in (throttle, steering, *other_axes))
                or any(v != 0 for v in other_axes)):
            self.disable('invalid_input')
            return False
        if not self.enabled:
            return False
        self.throttle = max(-1.0, min(1.0, throttle))
        self.steering = max(-1.0, min(1.0, steering))
        self.last_input = now
        self.reason = 'active' if self.throttle or self.steering else 'ready'
        return True

    def output(self, now):
        if not self.enabled:
            return 0.0, 0.0
        active = self.throttle != 0 or self.steering != 0
        timeout = self.input_timeout if active else self.idle_timeout
        if self.last_input is None or not 0 <= now - self.last_input < timeout:
            self.disable('input_timeout' if active else 'idle_timeout')
            return 0.0, 0.0
        limit = self.max_erpm if self.throttle >= 0 else self.max_reverse_erpm
        limit = min(limit, self.speed_limit)
        return self.throttle * limit, self.steering
