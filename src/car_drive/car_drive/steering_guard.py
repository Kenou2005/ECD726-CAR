"""Bounded steering with the existing monotonic enable/stop/watchdog rules."""

import math

from car_drive.guard import DriveGuard


class SteeringGuard(DriveGuard):
    def __init__(self, center=.5, left=.45, right=.55, calibrated=False,
                 command_timeout=.5, telemetry_timeout=1.0,
                 require_telemetry=True):
        if not all(math.isfinite(v) and 0 <= v <= 1 for v in (center, left, right)):
            raise ValueError('Servo calibration must be finite and within 0–1')
        if not min(left, right) < center < max(left, right):
            raise ValueError('Servo center must lie strictly between left and right')
        super().__init__(max_erpm=1.0, max_reverse_erpm=1.0,
                         command_timeout=command_timeout,
                         telemetry_timeout=telemetry_timeout,
                         require_telemetry=require_telemetry)
        self.center, self.left, self.right = center, left, right
        self.calibrated = calibrated
        self.has_controlled = False

    def enable(self, now):
        if not self.calibrated:
            return False, 'Confirm center, left and right calibration before enabling'
        success, message = super().enable(now)
        if success:
            self.has_controlled = True
        return success, message

    def position(self, now):
        output = self.output(now)
        # Starting a disabled node must not move the steering.
        if not self.has_controlled:
            return None
        if output.mode != 'speed':
            return self.center
        command = output.erpm
        endpoint = self.left if command > 0 else self.right
        return self.center + abs(command) * (endpoint - self.center)
