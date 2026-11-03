"""Verify pulse bounds and release behavior without opening any hardware."""

import contextlib
import io
import unittest
from unittest.mock import patch

import vesc_motor_test as test_tool


class Clock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, duration):
        if duration < 0:
            raise ValueError('Negative sleep')
        self.now += duration


class FakeVesc:
    def __init__(self, clock, **overrides):
        self.clock = clock
        self.commands = []
        self.released = False
        self.overrides = overrides

    def current(self, value):
        self.commands.append((self.clock.now, value))

    def telemetry(self):
        self.clock.now += .001
        if self.overrides.get('fail'):
            raise RuntimeError('Lost serial telemetry')
        return {'voltage_v': 11.6, 'motor_current_a': 2.0,
                'estimated_erpm': self.overrides.get('estimated_erpm', 200),
                'fault_code': self.overrides.get('fault_code', 0)}

    def release(self):
        self.released = True
        self.current(0)


class PulseTests(unittest.TestCase):
    def exercise(self, **overrides):
        clock = Clock()
        vesc = FakeVesc(clock, **overrides)
        with patch.object(test_tool, 'time', clock), contextlib.redirect_stdout(io.StringIO()):
            result = test_tool.pulse(vesc)
        return result, vesc

    def test_pulse_is_bounded_and_releases(self):
        (reason, _), vesc = self.exercise()
        self.assertEqual(reason, 'one-second pulse complete')
        self.assertTrue(vesc.released)
        self.assertEqual(vesc.commands[-1][1], 0)
        nonzero = [(stamp, value) for stamp, value in vesc.commands if value]
        self.assertTrue(nonzero)
        self.assertTrue(all(stamp < 1 and value == 2000 for stamp, value in nonzero))
        self.assertLessEqual(vesc.clock.now, 1.001)

    def test_fault_or_speed_stops_immediately(self):
        for overrides in ({'fault_code': 4}, {'estimated_erpm': 1000}):
            with self.subTest(**overrides):
                (reason, _), vesc = self.exercise(**overrides)
                self.assertEqual(reason, 'telemetry stop threshold reached')
                self.assertEqual([value for _, value in vesc.commands], [2000, 0])

    def test_lost_telemetry_releases(self):
        clock = Clock()
        vesc = FakeVesc(clock, fail=True)
        with patch.object(test_tool, 'time', clock):
            with self.assertRaisesRegex(RuntimeError, 'Lost serial telemetry'):
                test_tool.pulse(vesc)
        self.assertTrue(vesc.released)
        self.assertEqual(vesc.commands[-1][1], 0)

    def test_unapproved_current_is_rejected_before_write(self):
        vesc = object.__new__(test_tool.Vesc)
        with patch.object(test_tool.os, 'write') as write:
            with self.assertRaises(ValueError):
                vesc.current(10000)
            write.assert_not_called()


if __name__ == '__main__':
    unittest.main()
