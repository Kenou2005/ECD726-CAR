"""Exercise the steering adapter with fake telemetry; never open serial."""
import time

import pytest

rclpy = pytest.importorskip('rclpy')
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from std_msgs.msg import Bool, Float64
from std_srvs.srv import SetBool
from vesc_msgs.msg import VescStateStamped

from car_drive.steering_node import SteeringNode


@pytest.mark.parametrize('preview', [True, False])
def test_steering_interface_bounds_watchdog_and_stop(monkeypatch, preview):
    monkeypatch.setenv('ROS_DOMAIN_ID', '75')
    rclpy.init(args=['--ros-args', '-p', f'preview:={str(preview).lower()}',
                     '-p', 'calibrated:=true', '-p', 'command_timeout:=0.25',
                     '-p', 'telemetry_timeout:=0.25', '-p', 'use_sim_time:=true'])
    steering = SteeringNode()
    client = Node('steering_test_client')
    executor = SingleThreadedExecutor()
    executor.add_node(steering)
    executor.add_node(client)
    outputs = []
    topic = ('/steering/preview/servo_position' if preview
             else '/drive/vesc/commands/servo/position')
    subscription = client.create_subscription(Float64, topic,
                                               lambda m: outputs.append(m.data), 10)
    command = client.create_publisher(Float64, '/steering/command', 1)
    telemetry = client.create_publisher(VescStateStamped, '/drive/vesc/sensors/core', 1)
    stop = client.create_publisher(Bool, '/drive/stop', 1)
    enable = client.create_client(SetBool, '/steering/enable')

    def spin(duration, value=None, feedback=False):
        deadline = time.monotonic() + duration
        next_send = 0.0
        while time.monotonic() < deadline:
            now = time.monotonic()
            if now >= next_send:
                if value is not None:
                    command.publish(Float64(data=float(value)))
                if feedback:
                    telemetry.publish(VescStateStamped())
                next_send = now + .04
            executor.spin_once(timeout_sec=.005)

    def arm():
        assert enable.wait_for_service(timeout_sec=2)
        future = enable.call_async(SetBool.Request(data=True))
        executor.spin_until_future_complete(future, timeout_sec=2)
        assert future.done()
        return future.result().success

    try:
        spin(.15, value=1)
        assert not outputs
        if not preview:
            assert not arm()
        spin(.15, feedback=True)
        assert arm()
        spin(.15, value=10, feedback=True)
        assert outputs[-1] == .45
        spin(.15, value=-10, feedback=True)
        assert outputs[-1] == .55
        # Both watchdogs keep running with ROS simulation time paused.
        spin(.4, value=None, feedback=preview)
        assert not steering.guard.armed
        assert outputs[-1] == .5
        spin(.1, value=1, feedback=True)
        assert not steering.guard.armed and outputs[-1] == .5
        assert arm()
        spin(.1, value=1, feedback=True)
        stop.publish(Bool(data=True))
        spin(.05)
        assert outputs[-1] == .5 and not steering.guard.armed
        assert not arm()
        assert all(.45 <= x <= .55 for x in outputs)
        if preview:
            assert not client.get_publishers_info_by_topic(
                '/drive/vesc/commands/servo/position')
    finally:
        client.destroy_subscription(subscription)
        executor.shutdown()
        steering.destroy_node()
        client.destroy_node()
        rclpy.shutdown()
