#!/usr/bin/env python3
"""Repeat the bounded USB bench test; default to read-only preflight."""

import argparse
import binascii
import json
import math
import os
from pathlib import Path
import select
import signal
import struct
import sys
import termios
import time


DEVICE = '/dev/serial/by-id/usb-STMicroelectronics_ChibiOS_RT_Virtual_COM_Port_304-if00'


class Vesc:
    """Allow configuration reads and only zero or two-amp current commands."""

    def __init__(self, device):
        self.fd = os.open(device, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        self.original = termios.tcgetattr(self.fd)
        settings = termios.tcgetattr(self.fd)
        settings[0] = settings[1] = settings[3] = 0
        settings[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        settings[4] = settings[5] = termios.B115200
        settings[6][termios.VMIN] = settings[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, settings)
        termios.tcflush(self.fd, termios.TCIFLUSH)
        self.buffer = bytearray()
        self.zero_commands = 0

    def send(self, payload):
        if payload[0] not in (0, 4, 6, 14, 17):
            raise ValueError('Unsupported command')
        if payload[0] == 6 and (
                len(payload) != 5 or struct.unpack('>i', payload[1:])[0] not in (0, 2000)):
            raise ValueError('Only zero or 2 A current is allowed')
        frame = bytes([2, len(payload)]) + payload
        frame += binascii.crc_hqx(payload, 0).to_bytes(2, 'big') + b'\x03'
        if os.write(self.fd, frame) != len(frame):
            raise RuntimeError('Partial serial write')

    def current(self, milliamps):
        self.send(bytes([6]) + struct.pack('>i', milliamps))
        if milliamps == 0:
            self.zero_commands += 1

    def query(self, command, timeout=.08):
        if command not in (0, 4, 14, 17):
            raise ValueError('Not a read-only query')
        self.send(bytes([command]))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            while self.buffer:
                if self.buffer[0] not in (2, 3):
                    del self.buffer[0]
                    continue
                header = 2 if self.buffer[0] == 2 else 3
                if len(self.buffer) < header:
                    break
                length = int.from_bytes(self.buffer[1:header], 'big')
                if not 1 <= length <= 4096:
                    raise RuntimeError('Invalid serial response length')
                total = header + length + 3
                if len(self.buffer) < total:
                    break
                frame = bytes(self.buffer[:total])
                del self.buffer[:total]
                payload = frame[header:header + length]
                if (frame[-1] != 3 or binascii.crc_hqx(payload, 0)
                        != int.from_bytes(frame[-3:-1], 'big')):
                    raise RuntimeError('Invalid serial response checksum')
                if payload[0] == command:
                    return payload
            if select.select([self.fd], [], [], max(0, deadline - time.monotonic()))[0]:
                self.buffer.extend(os.read(self.fd, 4096))
        raise RuntimeError('Serial response timed out')

    def telemetry(self):
        payload = self.query(4)
        if len(payload) < 54:
            raise RuntimeError('Incomplete telemetry')
        return {
            'voltage_v': struct.unpack_from('>h', payload, 27)[0] / 10,
            'motor_current_a': struct.unpack_from('>i', payload, 5)[0] / 100,
            'estimated_erpm': struct.unpack_from('>i', payload, 23)[0],
            'fault_code': payload[53],
        }

    def preflight(self):
        firmware = self.query(0, 1)
        if len(firmware) < 4 or tuple(firmware[1:3]) != (5, 2):
            raise RuntimeError('This test is verified only for firmware 5.02')
        if firmware[3:].split(b'\0', 1)[0] != b'60_MK3':
            raise RuntimeError('Controller identity differs from the tested 60_MK3')
        motor = self.query(14, 1)
        app = self.query(17, 1)
        if (len(motor) < 13 or len(app) < 14
                or motor[1:5].hex() != '83d6207a' or app[1:5].hex() != 'c29ad144'):
            raise RuntimeError('Unexpected configuration format')
        limit = struct.unpack_from('>f', motor, 9)[0]
        timeout_ms = struct.unpack_from('>I', app, 6)[0]
        brake = struct.unpack_from('>f', app, 10)[0]
        if not math.isfinite(limit) or limit < 2:
            raise RuntimeError('Configured motor-current limit is below this test current')
        if not 0 < timeout_ms <= 1000 or brake != 0:
            raise RuntimeError('Expected a watchdog <= 1000 ms and zero timeout braking')
        self.check_idle()
        return {'firmware': '5.02', 'hardware': '60_MK3', 'watchdog_ms': timeout_ms}

    def check_idle(self):
        for _ in range(5):
            state = self.telemetry()
            if (state['fault_code'] or abs(state['estimated_erpm']) > 10
                    or abs(state['motor_current_a']) > .25
                    or not 10 < state['voltage_v'] < 13):
                raise RuntimeError('Preflight requires idle, fault-free telemetry at 10–13 V')
            time.sleep(.04)

    def release(self):
        """Try repeatedly even if an individual release write fails."""
        errors = []
        for _ in range(3):
            try:
                self.current(0)
            except Exception as error:
                errors.append(str(error))
            time.sleep(.02)
        if errors:
            print('Release write errors: ' + '; '.join(errors), file=sys.stderr, flush=True)

    def close(self):
        try:
            termios.tcsetattr(self.fd, termios.TCSANOW, self.original)
        finally:
            os.close(self.fd)


def pulse(vesc):
    """Send 2 A for at most a second and release even after a failed read."""
    samples = []
    started = time.monotonic()
    deadline = started + 1.0
    reason = 'one-second pulse complete'
    try:
        while time.monotonic() < deadline:
            cycle = time.monotonic()
            vesc.current(2000)
            state = vesc.telemetry()
            samples.append(state)
            print(json.dumps(state), flush=True)
            if (state['fault_code'] or abs(state['estimated_erpm']) >= 1000
                    or abs(state['motor_current_a']) > 3.5
                    or not 10 < state['voltage_v'] < 13):
                reason = 'telemetry stop threshold reached'
                break
            time.sleep(max(0, min(deadline - time.monotonic(),
                                  .05 - (time.monotonic() - cycle))))
    finally:
        vesc.release()
    return reason, samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pulse', action='store_true', help='Run the 2 A, one-second pulse')
    parser.add_argument('--inside-container', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not args.inside_container:
        if not Path(DEVICE).exists():
            parser.error('The tested VESC USB device is not connected')
        script = str(Path(__file__).resolve())
        command = [
            'docker', 'run', '--rm', '--init', '--pull=never', '--network=none',
            '--device=' + DEVICE + ':/dev/vesc',
            '--mount=type=bind,src=' + script + ',dst=/vesc_test.py,readonly',
            '--entrypoint=/usr/bin/python3', 'ros:jazzy-ros-base',
            '/vesc_test.py', '--inside-container',
        ]
        if args.pulse:
            command.append('--pulse')
        os.execvp(command[0], command)

    def interrupted(signum, frame):
        raise InterruptedError('Test interrupted')

    signal.signal(signal.SIGINT, interrupted)
    signal.signal(signal.SIGTERM, interrupted)
    vesc = None
    armed = False
    try:
        vesc = Vesc('/dev/vesc')
        print('Preflight: ' + json.dumps(vesc.preflight()), flush=True)
        if not args.pulse:
            print('Read-only check passed. No motor command sent.', flush=True)
            return 0
        print('Keep wheels lifted and hands clear. Ctrl+C releases current.', flush=True)
        for remaining in (3, 2, 1):
            print(f'Pulse starts in {remaining}...', flush=True)
            time.sleep(1)
        vesc.check_idle()
        armed = True
        reason, samples = pulse(vesc)
        print(reason + '; zero current commanded.', flush=True)
        for _ in range(20):
            state = vesc.telemetry()
            time.sleep(.05)
        print('Final telemetry: ' + json.dumps(state), flush=True)
        print('Speed is a sensorless estimate; check physical movement yourself.', flush=True)
        return 0
    except Exception as error:
        print(str(error), file=sys.stderr, flush=True)
        return 1
    finally:
        # Do not interrupt the final brief release attempt with a second Ctrl+C.
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        if vesc is not None:
            try:
                if armed:
                    vesc.release()
            finally:
                vesc.close()


if __name__ == '__main__':
    sys.exit(main())
