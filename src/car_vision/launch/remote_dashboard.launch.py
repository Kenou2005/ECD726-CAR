"""Compressed camera previews and a bridge that avoids raw image traffic."""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    """Expose compressed previews and selected telemetry to Foxglove."""
    return LaunchDescription([
        DeclareLaunchArgument('port', default_value='8765'),
        DeclareLaunchArgument('bridge', default_value='true'),
        DeclareLaunchArgument('color_fps', default_value='10.0'),
        DeclareLaunchArgument('depth_fps', default_value='5.0'),
        DeclareLaunchArgument('jpeg_quality', default_value='60'),
        DeclareLaunchArgument('h264', default_value='true'),
        DeclareLaunchArgument('h264_fps', default_value='15'),
        DeclareLaunchArgument('h264_bitrate_kbps', default_value='600'),
        Node(
            package='car_vision', executable='h264_preview', output='screen',
            condition=IfCondition(LaunchConfiguration('h264')),
            parameters=[{
                'fps': ParameterValue(LaunchConfiguration('h264_fps'), value_type=int),
                'bitrate_kbps': ParameterValue(
                    LaunchConfiguration('h264_bitrate_kbps'), value_type=int),
            }]),
        Node(
            package='car_vision', executable='dashboard_preview', output='screen',
            parameters=[{
                'color_fps': ParameterValue(LaunchConfiguration('color_fps'), value_type=float),
                'depth_fps': ParameterValue(LaunchConfiguration('depth_fps'), value_type=float),
                'jpeg_quality': ParameterValue(
                    LaunchConfiguration('jpeg_quality'), value_type=int),
            }]),
        Node(
            package='foxglove_bridge', executable='foxglove_bridge', output='screen',
            condition=IfCondition(LaunchConfiguration('bridge')),
            parameters=[{
                'port': ParameterValue(LaunchConfiguration('port'), value_type=int),
                'address': '0.0.0.0',
                'min_qos_depth': 1,
                # H.264 delta frames depend on earlier frames; allow a second
                # of history. JPEG publishers still offer only one frame.
                'max_qos_depth': 30,
                'send_buffer_limit': 1000000,
                # Channel advertisements share the control queue. A tiny
                # backlog disconnects clients during the initial handshake.
                'message_backlog_size': 64,
                'topic_whitelist': [
                    '^/dashboard/.*$', '^/camera_test$',
                    '^/camera/camera/.*/camera_info$', '^/tf(_static)?$',
                    '^/drive/status$', '^/drive/target_erpm$', '^/drive/vesc/sensors/core$',
                    '^/rosout$', '^/parameter_events$', '^/foxglove_bridge/sysinfo$',
                ],
            }]),
    ])
