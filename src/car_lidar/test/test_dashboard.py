"""Exercise the real bridge with synthetic LaserScan messages; no sensor or drive."""
import asyncio
import json
import os
import signal
import struct
import subprocess
import tempfile
import time

import pytest

rclpy = pytest.importorskip('rclpy')
websockets = pytest.importorskip('websockets')
from rclpy.serialization import deserialize_message
from sensor_msgs.msg import LaserScan


@pytest.mark.parametrize('argument', ['ip_address:=bad-address', 'bridge_port:=0'])
def test_invalid_launch_rejected_before_nodes_start(argument):
    result = subprocess.run([
        'ros2', 'launch', 'car_lidar', 'ust10lx.launch.py', argument],
        capture_output=True, text=True, timeout=10,
        env=dict(os.environ, ROS_DOMAIN_ID='94'))
    assert result.returncode != 0
    assert 'process started with pid' not in result.stdout + result.stderr


def test_scan_reaches_read_only_dashboard():
    context = rclpy.context.Context()
    context.init(domain_id=94)
    node = rclpy.create_node('synthetic_lidar_test', context=context)
    publisher = node.create_publisher(LaserScan, '/scan', 10)
    scan = LaserScan()
    scan.header.frame_id = 'laser'
    scan.angle_min = -1.0
    scan.angle_max = 1.0
    scan.angle_increment = 1.0
    scan.range_min = .06
    scan.range_max = 10.0
    scan.scan_time = .025
    scan.ranges = [1.0, 2.0, 3.0]

    with tempfile.TemporaryFile(mode='w+') as log:
        process = subprocess.Popen([
            'ros2', 'launch', 'car_lidar', 'ust10lx.launch.py',
            'driver:=false', 'address:=127.0.0.1', 'bridge_port:=18766'],
            env=dict(os.environ, ROS_DOMAIN_ID='94'), stdout=log,
            stderr=subprocess.STDOUT, text=True, start_new_session=True)

        async def exercise():
            for _ in range(120):
                try:
                    ws = await websockets.connect('ws://127.0.0.1:18766',
                        subprotocols=['foxglove.sdk.v1', 'foxglove.websocket.v1'])
                    break
                except OSError:
                    assert process.poll() is None
                    await asyncio.sleep(.05)
            else:
                raise AssertionError('LiDAR viewer did not start')
            server_info = None
            received_scan = None
            subscribed = False
            try:
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline and received_scan is None:
                    scan.header.stamp = node.get_clock().now().to_msg()
                    publisher.publish(scan)
                    try:
                        message = await asyncio.wait_for(ws.recv(), .1)
                    except asyncio.TimeoutError:
                        continue
                    if isinstance(message, str):
                        event = json.loads(message)
                        if event['op'] == 'serverInfo':
                            server_info = event
                        elif event['op'] == 'advertise' and not subscribed:
                            for channel in event['channels']:
                                if channel['topic'] == '/scan':
                                    assert channel['schemaName'] == 'sensor_msgs/msg/LaserScan'
                                    await ws.send(json.dumps({'op': 'subscribe',
                                        'subscriptions': [{'id': 17, 'channelId': channel['id']}]}))
                                    subscribed = True
                    elif message[0] == 1 and struct.unpack_from('<I', message, 1)[0] == 17:
                        received_scan = deserialize_message(message[13:], LaserScan)
                assert received_scan is not None
                assert received_scan.header.frame_id == 'laser'
                assert list(received_scan.ranges) == [1.0, 2.0, 3.0]
                assert server_info is not None
                assert 'clientPublish' not in server_info['capabilities']
                assert 'services' not in server_info['capabilities']
                # Malformed or legacy clients must not gain a ROS publisher.
                assert node.count_publishers('/lidar/forbidden_test') == 0
                await ws.send(json.dumps({'op': 'advertise', 'channels': [{
                    'id': 99, 'topic': '/lidar/forbidden_test', 'encoding': 'cdr',
                    'schemaName': 'sensor_msgs/msg/LaserScan'}]}))
                await asyncio.sleep(.5)
                assert node.count_publishers('/lidar/forbidden_test') == 0
                names = [name for name, _ in node.get_node_names_and_namespaces()]
                assert not any('vesc' in name or 'drive' in name or 'steering' in name
                               for name in names)
            finally:
                await ws.close()

        try:
            asyncio.run(exercise())
        finally:
            if process.poll() is None:
                process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=12)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=2)
            log.seek(0)
            output = log.read()
            node.destroy_node()
            context.shutdown()
        assert process.returncode == 0, output
