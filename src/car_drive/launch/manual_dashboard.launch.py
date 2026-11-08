"""Built-in Foxglove controls over a restricted bridge; preview is default."""
import json
from pathlib import Path

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.actions import OpaqueFunction, RegisterEventHandler, EmitEvent
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

from car_drive.manual_input import ManualInput
from car_drive.steering_guard import SteeringGuard


def start(context):
    def value(name):
        return LaunchConfiguration(name).perform(context)

    preview_text = value('preview').lower()
    if preview_text not in ('true', 'false'):
        raise ValueError('preview must be true or false')
    preview = preview_text == 'true'
    max_erpm, reverse = float(value('max_erpm')), float(value('max_reverse_erpm'))
    ManualInput(max_erpm=max_erpm, max_reverse_erpm=reverse)
    # Zero is the hardware default; preview alone gets a simulated ERPM range.
    profile_path = Path(__file__).resolve().parents[1] / 'config/steering_calibration.json'
    profile = json.loads(profile_path.read_text())
    if profile.get('calibrated') is not True:
        raise ValueError('A confirmed steering profile is required')
    SteeringGuard(center=profile['center'], left=profile['left'], right=profile['right'])
    port = int(value('bridge_port'))
    if not 1 <= port <= 65535:
        raise ValueError('bridge_port must be a valid TCP port')
    drive = IncludeLaunchDescription(PythonLaunchDescriptionSource(
        str(Path(__file__).with_name('drive.launch.py'))), launch_arguments={
            'preview': str(preview).lower(), 'port': value('port'),
            'max_erpm': str(max_erpm), 'max_reverse_erpm': str(reverse),
            'steering': 'true', 'steering_calibrated': 'true',
            'steering_center': str(profile['center']),
            'steering_left': str(profile['left']),
            'steering_right': str(profile['right']),
        }.items())
    adapter = Node(package='car_drive', executable='manual_node', name='manual_node',
                   output='screen', parameters=[{'preview': preview,
                    'max_erpm': max_erpm, 'max_reverse_erpm': reverse,
                    'initial_erpm_limit': float(value('initial_erpm_limit'))}])
    bridge = Node(package='foxglove_bridge', executable='foxglove_bridge',
                  name='foxglove_bridge', output='screen', parameters=[{
        'address': value('address'), 'port': port,
        'capabilities': ['clientPublish', 'services', 'connectionGraph'],
        'client_topic_whitelist': ['^/manual/teleop$', '^/drive/stop$',
                                  '^/manual/enable_request$', '^/manual/reset_stop_request$',
                                  '^/manual/steering_target$', '^/manual/erpm_limit$'],
        'service_whitelist': ['^/manual/enable$', '^/manual/reset_stop$'],
        'topic_whitelist': [
            # Advertise input schemas too: native Foxglove panels need these
            # message definitions to serialize Publish and Teleop requests.
            '^/manual/teleop$', '^/manual/steering_target$', '^/drive/stop$',
            '^/manual/enable_request$', '^/manual/reset_stop_request$',
            '^/manual/erpm_limit$',
            '^/manual/status$', '^/drive/status$', '^/drive/target_erpm$',
            '^/steering/status$', '^/steering/preview/servo_position$',
            '^/drive/preview/.*$', '^/drive/vesc/sensors/.*$',
            '^/dashboard/.*$', '^/camera_test$',
            '^/scan$', '^/lidar/status$', '^/diagnostics$',
            '^/camera/camera/.*/camera_info$', '^/tf(_static)?$', '^/rosout$',
        ],
        'min_qos_depth': 1, 'max_qos_depth': 30,
        'send_buffer_limit': 1000000, 'message_backlog_size': 64,
    }])
    handlers = [RegisterEventHandler(OnProcessExit(target_action=node,
        on_exit=[EmitEvent(event=Shutdown(reason='Manual dashboard process exited'))]))
        for node in (adapter, bridge)]
    return handlers + [drive, adapter, bridge]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('preview', default_value='true'),
        DeclareLaunchArgument('port', default_value='/dev/vesc'),
        DeclareLaunchArgument('max_erpm', default_value='0.0'),
        DeclareLaunchArgument('max_reverse_erpm', default_value='0.0'),
        DeclareLaunchArgument('initial_erpm_limit', default_value='250.0'),
        DeclareLaunchArgument('bridge_port', default_value='8765'),
        DeclareLaunchArgument('address', default_value='127.0.0.1'),
        OpaqueFunction(function=start),
    ])
