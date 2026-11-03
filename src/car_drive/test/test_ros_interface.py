"""Exercise real ROS topics/services without a serial driver or motor."""

import json
import time

import pytest

rclpy = pytest.importorskip('rclpy')

from rclpy.executors import SingleThreadedExecutor  # noqa: E402
from rclpy.node import Node  # noqa: E402
from rclpy.parameter import Parameter  # noqa: E402
from std_msgs.msg import Bool, Float64, String  # noqa: E402
from std_srvs.srv import SetBool, Trigger  # noqa: E402
from vesc_msgs.msg import VescStateStamped  # noqa: E402

from car_drive.drive_node import DriveNode  # noqa: E402


@pytest.fixture
def ros_session(request, monkeypatch):
    monkeypatch.setenv('ROS_DOMAIN_ID', '73')
    preview = getattr(request, 'param', True)
    rclpy.init(args=[
        '--ros-args', '-p', f'preview:={str(preview).lower()}',
        '-p', 'max_erpm:=1000.0', '-p', 'command_timeout:=0.3',
        '-p', 'telemetry_timeout:=0.3', '-p', 'use_sim_time:=true'])
    drive = DriveNode()
    client = Node('drive_test_client')
    executor = SingleThreadedExecutor()
    executor.add_node(drive)
    executor.add_node(client)
    messages = {'speed': [], 'current': [], 'status': []}
    prefix = '/drive/preview' if preview else '/drive/vesc/commands/motor'
    subscriptions = [
        client.create_subscription(
            Float64, prefix + '/speed', lambda m: messages['speed'].append(m.data), 10),
        client.create_subscription(
            Float64, prefix + '/current', lambda m: messages['current'].append(m.data), 10),
        client.create_subscription(
            String, '/drive/status', lambda m: messages['status'].append(json.loads(m.data)), 10),
    ]
    command = client.create_publisher(Float64, '/drive/command_erpm', 1)
    telemetry = client.create_publisher(VescStateStamped, '/drive/vesc/sensors/core', 1)
    stop = client.create_publisher(Bool, '/drive/stop', 1)
    enable = client.create_client(SetBool, '/drive/enable')
    reset = client.create_client(Trigger, '/drive/reset_stop')

    def spin(duration, send_command=None, send_telemetry=False):
        deadline = time.monotonic() + duration
        next_send = 0.0
        while time.monotonic() < deadline:
            now = time.monotonic()
            if now >= next_send:
                if send_command is not None:
                    command.publish(Float64(data=send_command))
                if send_telemetry:
                    telemetry.publish(VescStateStamped())
                next_send = now + 0.04
            executor.spin_once(timeout_sec=0.005)

    def call(service, service_request):
        assert service.wait_for_service(timeout_sec=2.0)
        future = service.call_async(service_request)
        executor.spin_until_future_complete(future, timeout_sec=2.0)
        assert future.done()
        return future.result()

    spin(0.15)
    try:
        yield drive, client, messages, spin, call, enable, reset, stop
    finally:
        subscriptions.clear()
        executor.shutdown()
        drive.destroy_node()
        client.destroy_node()
        rclpy.shutdown()


def test_preview_services_topics_and_timeout_with_paused_sim_time(ros_session):
    drive, client, messages, spin, call, enable, _, _ = ros_session
    spin(0.1, send_command=500.0)
    assert not messages['speed']
    assert messages['current'][-1] == 0.0
    assert call(enable, SetBool.Request(data=True)).success
    spin(0.15, send_command=5000.0)
    assert messages['speed'][-1] == 1000.0
    assert messages['status'][-1]['mode'] == 'preview'
    hardware_publishers = [info for topic in (
        '/drive/vesc/commands/motor/speed', '/drive/vesc/commands/motor/current')
        for info in client.get_publishers_info_by_topic(topic)
        if info.node_name == 'drive_node']
    assert not hardware_publishers
    result = drive.set_parameters([Parameter('preview', value=False)])
    assert not result[0].successful
    spin(0.45)
    assert not drive.guard.armed
    assert messages['status'][-1]['state'] == 'command_timeout'
    assert messages['current'][-1] == 0.0
    count = len(messages['speed'])
    spin(0.1, send_command=500.0)
    assert len(messages['speed']) == count


@pytest.mark.parametrize('ros_session', [False], indirect=True)
def test_hardware_mode_requires_telemetry_and_disarms_on_telemetry_loss(ros_session):
    drive, _, messages, spin, call, enable, _, _ = ros_session
    assert not call(enable, SetBool.Request(data=True)).success
    spin(0.15, send_telemetry=True)
    assert call(enable, SetBool.Request(data=True)).success
    spin(0.15, send_command=500.0, send_telemetry=True)
    assert messages['speed'][-1] == 500.0
    spin(0.5, send_command=500.0)
    assert not drive.guard.armed
    assert messages['status'][-1]['state'] == 'telemetry_lost'
    assert messages['current'][-1] == 0.0
    count = len(messages['speed'])
    spin(0.1, send_command=500.0, send_telemetry=True)
    assert len(messages['speed']) == count
    assert call(enable, SetBool.Request(data=True)).success
    spin(0.1, send_command=500.0, send_telemetry=True)
    assert len(messages['speed']) > count
    assert call(enable, SetBool.Request(data=False)).success
    spin(0.05)
    assert messages['current'][-1] == 0.0


def test_stop_topic_requires_clear_reset_and_fresh_enable(ros_session):
    drive, _, messages, spin, call, enable, reset, stop = ros_session
    assert call(enable, SetBool.Request(data=True)).success
    spin(0.1, send_command=500.0)
    stop.publish(Bool(data=True))
    spin(0.1)
    assert not drive.guard.armed
    assert messages['current'][-1] == 0.0
    assert not call(reset, Trigger.Request()).success
    stop.publish(Bool(data=False))
    spin(0.1)
    assert not call(enable, SetBool.Request(data=True)).success
    assert call(reset, Trigger.Request()).success
    assert not drive.guard.armed
    assert call(enable, SetBool.Request(data=True)).success
    spin(0.05)
    assert drive.guard.output(time.monotonic()).mode == 'release'
