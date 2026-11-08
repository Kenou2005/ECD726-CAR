"""Sensor-only UST-10LX startup; no drive nodes or assumed mounting transform."""
import ipaddress
import re
from pathlib import Path

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, EmitEvent, OpaqueFunction
from launch.actions import RegisterEventHandler
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def start(context):
    def value(name):
        return LaunchConfiguration(name).perform(context)

    def boolean(name):
        result = value(name).lower()
        if result not in ('true', 'false'):
            raise ValueError(f'{name} must be true or false')
        return result == 'true'

    def port(name):
        result = int(value(name))
        if not 1 <= result <= 65535:
            raise ValueError(f'{name} must be a valid TCP port')
        return result

    driver, viewer = boolean('driver'), boolean('viewer')
    ip = str(ipaddress.IPv4Address(value('ip_address')))
    address = str(ipaddress.IPv4Address(value('address')))
    ip_port, bridge_port = port('ip_port'), port('bridge_port')
    frame = value('frame')
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_/]*', frame):
        raise ValueError('frame must start with a letter and contain letters, digits, _ or /')
    if not driver and not viewer:
        raise ValueError('Enable at least one of driver or viewer')

    nodes = []
    if driver:
        nodes.append(Node(
            package='urg_node', executable='urg_node_driver', name='urg_node',
            output='screen', parameters=[
                str(Path(__file__).resolve().parents[1] / 'config/ust10lx.yaml'),
                {'ip_address': ip, 'ip_port': ip_port, 'laser_frame_id': frame}],
            remappings=[('scan', '/scan'), ('laser_status', '/lidar/status')]))
    if viewer:
        nodes.append(Node(
            package='foxglove_bridge', executable='foxglove_bridge',
            name='lidar_foxglove_bridge', output='screen', parameters=[{
                'address': address, 'port': bridge_port,
                'capabilities': ['connectionGraph'],
                'client_topic_whitelist': ['^$'],
                'service_whitelist': ['^$'],
                'topic_whitelist': ['^/scan$', '^/lidar/status$',
                                    '^/diagnostics$', '^/tf(_static)?$', '^/rosout$'],
                'min_qos_depth': 1, 'max_qos_depth': 10,
                'send_buffer_limit': 1000000, 'message_backlog_size': 16,
            }]))
    handlers = [RegisterEventHandler(OnProcessExit(
        target_action=node,
        on_exit=[EmitEvent(event=Shutdown(reason='LiDAR process exited'))]))
        for node in nodes]
    return handlers + nodes


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('ip_address', default_value='192.168.0.10'),
        DeclareLaunchArgument('ip_port', default_value='10940'),
        DeclareLaunchArgument('frame', default_value='laser'),
        DeclareLaunchArgument('driver', default_value='true'),
        DeclareLaunchArgument('viewer', default_value='true'),
        DeclareLaunchArgument('address', default_value='127.0.0.1'),
        DeclareLaunchArgument('bridge_port', default_value='8765'),
        OpaqueFunction(function=start),
    ])
