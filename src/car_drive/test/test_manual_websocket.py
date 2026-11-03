"""Actual bridge client-publish path in a USB-free preview process."""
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
from rclpy.serialization import deserialize_message, serialize_message
from geometry_msgs.msg import Twist
from std_msgs.msg import Bool, Float64, String


@pytest.mark.parametrize('max_erpm,reverse_erpm', [
    (0.0, 0.0), (1000.0, 0.0), (1000.0, 500.0), (20000.0, 20000.0)])
def test_manual_controls_over_real_foxglove_bridge(max_erpm, reverse_erpm):
    context = rclpy.context.Context()
    context.init(domain_id=82)
    graph = rclpy.create_node('manual_bridge_test_graph', context=context)
    env = dict(os.environ, ROS_DOMAIN_ID='82')
    launch_log = tempfile.TemporaryFile(mode='w+')
    process = subprocess.Popen([
        'ros2', 'launch', 'car_drive', 'manual_dashboard.launch.py',
        'preview:=true', f'max_erpm:={max_erpm}',
        f'max_reverse_erpm:={reverse_erpm}', 'bridge_port:=18765',
        f'initial_erpm_limit:={max(max_erpm, reverse_erpm)}',
        'address:=127.0.0.1'], env=env, stdout=launch_log,
        stderr=subprocess.STDOUT, text=True, start_new_session=True)

    async def exercise():
        for _ in range(100):
            try:
                ws = await websockets.connect('ws://127.0.0.1:18765',
                    subprotocols=['foxglove.sdk.v1', 'foxglove.websocket.v1'])
                break
            except OSError:
                assert process.poll() is None
                await asyncio.sleep(.05)
        else:
            raise AssertionError('Preview bridge did not start')
        subscriptions = {}
        latest = {}
        values = {'speed': [], 'current': [], 'steering': []}
        statuses = []
        desired = {'/manual/status': String,
                   '/drive/preview/speed': Float64,
                   '/drive/preview/current': Float64,
                   '/steering/preview/servo_position': Float64}
        advertised_topics = set()
        schemas = {}
        stop_read = False

        async def receive():
            nonlocal stop_read
            while not stop_read:
                try:
                    message = await asyncio.wait_for(ws.recv(), .5)
                except asyncio.TimeoutError:
                    continue
                if isinstance(message, str):
                    m = json.loads(message)
                    if m['op'] == 'advertise':
                        for channel in m['channels']:
                            topic = channel['topic']
                            advertised_topics.add(topic)
                            schemas[topic] = channel.get('schema', '')
                            if topic in desired:
                                sub_id = channel['id'] + 100
                                subscriptions[sub_id] = (topic, desired[topic])
                                await ws.send(json.dumps({'op':'subscribe',
                                    'subscriptions':[{'id':sub_id, 'channelId':channel['id']}]}))
                    elif m['op'] == 'status':
                        statuses.append(m)
                elif message[0] == 1:
                    sub_id = struct.unpack_from('<I', message, 1)[0]
                    if sub_id in subscriptions:
                        topic, datatype = subscriptions[sub_id]
                        decoded = deserialize_message(message[13:], datatype)
                        latest[topic] = json.loads(decoded.data) if datatype is String else decoded.data
                        if topic.endswith('/speed'):
                            values['speed'].append(decoded.data)
                        elif topic.endswith('/current'):
                            values['current'].append(decoded.data)
                        elif topic.endswith('/servo_position'):
                            values['steering'].append(decoded.data)

        receiver = asyncio.create_task(receive())

        async def until(predicate, timeout=3):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if receiver.done():
                    await receiver
                if predicate():
                    return
                await asyncio.sleep(.02)
            raise AssertionError(f'Condition timed out: {latest}; bridge statuses: {statuses}')

        async def publish(channel, message):
            await ws.send(bytes([1]) + struct.pack('<I', channel) + serialize_message(message))

        try:
            await until(lambda: '/manual/status' in latest)
            await until(lambda: latest['/manual/status'].get('drive') is not None
                        and latest['/manual/status'].get('steering') is not None)
            assert latest['/manual/status']['mode'] == 'preview'
            assert latest['/manual/status']['max_erpm'] == max_erpm
            assert latest['/manual/status']['max_reverse_erpm'] == reverse_erpm
            assert not latest['/manual/status']['enabled']
            await until(lambda: all(topic in schemas for topic in (
                '/manual/teleop', '/manual/enable_request', '/manual/steering_target')))
            assert 'linear' in schemas['/manual/teleop']
            assert 'bool data' in schemas['/manual/enable_request']
            assert 'float64 data' in schemas['/manual/steering_target']
            assert '/drive/vesc/commands/motor/speed' not in advertised_topics
            await ws.send(json.dumps({'op':'advertise', 'channels':[
                {'id':1,'topic':'/manual/teleop','encoding':'cdr','schemaName':'geometry_msgs/msg/Twist'},
                {'id':2,'topic':'/manual/enable_request','encoding':'cdr','schemaName':'std_msgs/msg/Bool'},
                {'id':3,'topic':'/drive/stop','encoding':'cdr','schemaName':'std_msgs/msg/Bool'},
                {'id':4,'topic':'/manual/reset_stop_request','encoding':'cdr','schemaName':'std_msgs/msg/Bool'},
                {'id':5,'topic':'/manual/steering_target','encoding':'cdr','schemaName':'std_msgs/msg/Float64'},
                {'id':6,'topic':'/manual/erpm_limit','encoding':'cdr','schemaName':'std_msgs/msg/Float64'},
            ]}))
            await asyncio.sleep(.3)
            await until(lambda: graph.count_publishers('/manual/teleop') == 1)
            await publish(2, Bool(data=True))
            await until(lambda: latest['/manual/status']['enabled'])
            command = Twist()
            command.linear.x = .25
            await publish(5, Float64(data=.5))
            await until(lambda: values['steering'] and values['steering'][-1] == .25)
            for _ in range(8):
                await publish(1, command)
                await asyncio.sleep(.05)
            await until(lambda: .25 in values['steering'] and (
                (max_erpm == 0 and 0.0 in values['current'])
                or (max_erpm > 0 and max_erpm * .25 in values['speed'])))
            if max_erpm == 0:
                assert latest['/manual/status']['drive']['enabled'] is False
                assert values['speed'] == []  # Disabled drive releases current.
            # Stop-on-release message immediately releases and centers.
            await publish(1, Twist())
            await until(lambda: values['steering'][-1] == .5)
            if reverse_erpm:
                reverse = Twist()
                reverse.linear.x = -1.0
                for _ in range(5):
                    await publish(1, reverse)
                    await asyncio.sleep(.05)
                await until(lambda: -reverse_erpm in values['speed'])
                await publish(1, Twist())
                await until(lambda: latest['/manual/status']['state'] == 'ready')
                assert latest['/manual/status']['enabled']
                await publish(6, Float64(data=400.0))
                await until(lambda: latest['/manual/status']['erpm_limit'] == 400)
                assert latest['/manual/status']['effective_forward_erpm'] == 400
                assert latest['/manual/status']['effective_reverse_erpm'] == 400
                for _ in range(4):
                    await publish(1, command)
                    await asyncio.sleep(.05)
                await until(lambda: 100.0 in values['speed'])
                await publish(6, Float64(data=500.0))
                await until(lambda: latest['/manual/status']['last_action']['success'] is False)
                assert latest['/manual/status']['erpm_limit'] == 400
                await publish(1, Twist())
                await until(lambda: latest['/manual/status']['state'] == 'ready')
                await publish(6, Float64(data=max(max_erpm, reverse_erpm)))
                await until(lambda: latest['/manual/status']['erpm_limit'] == max(max_erpm, reverse_erpm))
            # Loss of a held command disables controls and cannot self-resume.
            await publish(1, command)
            await until(lambda: latest['/manual/status']['state'] == 'input_timeout')
            await publish(1, command)
            await asyncio.sleep(.15)
            assert not latest['/manual/status']['enabled']
            await publish(2, Bool(data=True))
            await until(lambda: latest['/manual/status']['enabled'])
            await publish(3, Bool(data=True))
            await until(lambda: latest['/manual/status']['stop_latched'])
            await publish(2, Bool(data=True))
            await asyncio.sleep(.2)
            assert not latest['/manual/status']['enabled']
            await publish(4, Bool(data=True))
            await until(lambda: not latest['/manual/status']['stop_latched'])
            assert not latest['/manual/status']['enabled']
            await publish(2, Bool(data=True))
            await until(lambda: latest['/manual/status']['enabled'])
            await publish(2, Bool(data=False))
            await until(lambda: not latest['/manual/status']['enabled'])
            # The bridge must reject a publisher that bypasses the guards.
            await ws.send(json.dumps({'op':'advertise', 'channels':[
                {'id':99,'topic':'/drive/vesc/commands/motor/speed',
                 'encoding':'cdr','schemaName':'std_msgs/msg/Float64'}]}))
            # SDK bridges log rejection without necessarily sending a status
            # frame. Inspect the ROS graph for an actual bypass publisher.
            await asyncio.sleep(.5)
            assert graph.count_publishers('/drive/vesc/commands/motor/speed') == 0
            assert all(-reverse_erpm <= s <= max_erpm for s in values['speed'])
            assert all(0 <= s <= 1 for s in values['steering'])
        finally:
            stop_read = True
            receiver.cancel()
            await asyncio.gather(receiver, return_exceptions=True)
            await ws.close()

    try:
        asyncio.run(exercise())
    finally:
        if process.poll() is None:
            # Let ROS launch propagate shutdown once to its children.
            process.send_signal(signal.SIGINT)
        try:
            process.wait(timeout=12)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=2)
        launch_log.seek(0)
        output = launch_log.read()
        launch_log.close()
        from pathlib import Path
        Path('/tmp/manual-websocket-launch.log').write_text(output)
        graph.destroy_node()
        context.shutdown()
    assert process.returncode == 0, output
