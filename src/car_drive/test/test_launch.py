"""Check installed launch behavior in an isolated ROS domain."""

import json
import os
import signal
import subprocess
import time

import pytest

rclpy = pytest.importorskip('rclpy')

from rclpy.node import Node  # noqa: E402
from std_msgs.msg import String  # noqa: E402
from std_srvs.srv import SetBool  # noqa: E402


def test_installed_default_launch_is_preview_and_cannot_enable(monkeypatch):
    monkeypatch.setenv('ROS_DOMAIN_ID', '74')
    rclpy.init(args=[])
    listener = Node('drive_launch_test')
    statuses = []
    subscription = listener.create_subscription(
        String, '/drive/status', lambda msg: statuses.append(json.loads(msg.data)), 10)
    enable = listener.create_client(SetBool, '/drive/enable')
    process = subprocess.Popen(
        ['ros2', 'launch', 'car_drive', 'drive.launch.py'],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        start_new_session=True)
    try:
        deadline = time.monotonic() + 5.0
        while not statuses and time.monotonic() < deadline:
            assert process.poll() is None, 'Preview launch exited unexpectedly'
            rclpy.spin_once(listener, timeout_sec=0.05)
        assert statuses, 'No drive status received from installed launch'
        assert statuses[-1]['mode'] == 'preview'
        assert statuses[-1]['enabled'] is False
        assert statuses[-1]['max_erpm'] == 0.0
        assert not listener.get_publishers_info_by_topic('/drive/vesc/commands/motor/speed')
        assert not listener.get_publishers_info_by_topic('/drive/vesc/commands/motor/current')
        assert enable.wait_for_service(timeout_sec=2.0)
        future = enable.call_async(SetBool.Request(data=True))
        rclpy.spin_until_future_complete(listener, future, timeout_sec=2.0)
        assert future.done() and not future.result().success
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGINT)
        try:
            output, _ = process.communicate(timeout=6.0)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            output, _ = process.communicate(timeout=2.0)
        listener.destroy_subscription(subscription)
        listener.destroy_node()
        rclpy.shutdown()
    assert process.returncode == 0, output


@pytest.mark.parametrize(('arguments', 'expected'), [
    (['preview:=false'], 'Hardware mode requires port'),
    (['max_erpm:=nan'], 'Limits and timeouts must be finite'),
    (['steering:=true', 'steering_left:=0.7', 'steering_right:=0.8'],
     'Servo center must lie strictly between left and right'),
])
def test_launch_rejects_invalid_setup_before_starting_processes(arguments, expected):
    env = dict(os.environ, ROS_DOMAIN_ID='74')
    result = subprocess.run(
        ['ros2', 'launch', 'car_drive', 'drive.launch.py', *arguments],
        capture_output=True, text=True, timeout=10.0, env=env)
    assert result.returncode != 0
    assert expected in result.stdout + result.stderr
    assert 'process started with pid' not in result.stdout + result.stderr


def test_installed_steering_preview_starts_without_hardware_output(monkeypatch):
    monkeypatch.setenv('ROS_DOMAIN_ID', '76')
    rclpy.init(args=[])
    listener = Node('steering_launch_test')
    statuses = []
    subscription = listener.create_subscription(
        String, '/steering/status', lambda msg: statuses.append(json.loads(msg.data)), 10)
    enable = listener.create_client(SetBool, '/steering/enable')
    process = subprocess.Popen(
        ['ros2', 'launch', 'car_drive', 'drive.launch.py', 'steering:=true'],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        start_new_session=True)
    try:
        deadline = time.monotonic() + 5
        while not statuses and time.monotonic() < deadline:
            assert process.poll() is None
            rclpy.spin_once(listener, timeout_sec=.05)
        assert statuses and statuses[-1]['mode'] == 'preview'
        assert not statuses[-1]['enabled'] and not statuses[-1]['calibrated']
        assert not listener.get_publishers_info_by_topic(
            '/drive/vesc/commands/servo/position')
        assert enable.wait_for_service(timeout_sec=2)
        future = enable.call_async(SetBool.Request(data=True))
        rclpy.spin_until_future_complete(listener, future, timeout_sec=2)
        assert future.done() and not future.result().success
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGINT)
        output, _ = process.communicate(timeout=6)
        listener.destroy_subscription(subscription)
        listener.destroy_node()
        rclpy.shutdown()
    assert process.returncode == 0, output
