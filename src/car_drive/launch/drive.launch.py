"""Start preview by default, or the guarded serial driver when requested."""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, EmitEvent, OpaqueFunction
from launch.actions import RegisterEventHandler
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

from car_drive.guard import DriveGuard
from car_drive.steering_guard import SteeringGuard


def start(context):
    def value(name):
        return LaunchConfiguration(name).perform(context)

    preview_text = value('preview').lower()
    if preview_text not in ('true', 'false'):
        raise ValueError('preview must be true or false')
    preview = preview_text == 'true'
    steering_text = value('steering').lower()
    calibration_text = value('steering_calibrated').lower()
    if steering_text not in ('true', 'false') or calibration_text not in ('true', 'false'):
        raise ValueError('steering and steering_calibrated must be true or false')
    steering = steering_text == 'true'
    limits = {name: float(value(name)) for name in (
        'max_erpm', 'max_reverse_erpm', 'command_timeout', 'telemetry_timeout')}
    DriveGuard(**limits)  # Validate before launching either process.
    guard = Node(package='car_drive', executable='drive_node', name='drive_node',
                 output='screen', parameters=[{'preview': preview, **limits}])
    nodes = [guard]
    steering_params = None
    if steering:
        steering_params = {
            'center': float(value('steering_center')),
            'left': float(value('steering_left')),
            'right': float(value('steering_right')),
            'calibrated': calibration_text == 'true',
            'command_timeout': limits['command_timeout'],
            'telemetry_timeout': limits['telemetry_timeout'],
        }
        SteeringGuard(**steering_params)
        nodes.append(Node(package='car_drive', executable='steering_node',
                          name='steering_node', output='screen',
                          parameters=[{'preview': preview, **steering_params}]))
    if not preview:
        port = value('port')
        if not port.startswith('/dev/'):
            raise ValueError('Hardware mode requires port:=/dev/<USB serial device>')
        # Use explicit limits, never upstream sample vehicle calibration.
        remappings = [
            ('commands/motor/duty_cycle', 'unused/duty_cycle'),
            ('commands/motor/brake', 'unused/brake'),
            ('commands/motor/position', 'unused/position'),
        ]
        if not steering:
            remappings.append(('commands/servo/position', 'unused/servo'))
        driver = Node(
            package='vesc_driver', executable='vesc_driver_node',
            name='vesc_driver', namespace='/drive/vesc', output='screen',
            parameters=[{
                'port': port,
                'speed_min': -limits['max_reverse_erpm'],
                'speed_max': limits['max_erpm'],
                'current_min': 0.0, 'current_max': 0.0,
                'brake_min': 0.0, 'brake_max': 0.0,
                'duty_cycle_min': 0.0, 'duty_cycle_max': 0.0,
                'position_min': 0.0, 'position_max': 0.0,
                'servo_min': min(steering_params['left'], steering_params['right'])
                if steering else 0.0,
                'servo_max': max(steering_params['left'], steering_params['right'])
                if steering else 0.0,
            }],
            remappings=remappings,
        )
        nodes.append(driver)
    # Install handlers before processes start. No automatic hardware respawn.
    handlers = [RegisterEventHandler(OnProcessExit(
        target_action=node, on_exit=[EmitEvent(event=Shutdown(
            reason='Drive process exited; restarting requires explicit enable'))]))
        for node in nodes]
    return handlers + nodes


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('preview', default_value='true'),
        DeclareLaunchArgument('steering', default_value='false'),
        DeclareLaunchArgument('steering_calibrated', default_value='false'),
        DeclareLaunchArgument('steering_center', default_value='0.5'),
        DeclareLaunchArgument('steering_left', default_value='0.45'),
        DeclareLaunchArgument('steering_right', default_value='0.55'),
        DeclareLaunchArgument('port', default_value=''),
        DeclareLaunchArgument('max_erpm', default_value='0.0'),
        DeclareLaunchArgument('max_reverse_erpm', default_value='0.0'),
        DeclareLaunchArgument('command_timeout', default_value='0.5'),
        DeclareLaunchArgument('telemetry_timeout', default_value='1.0'),
        OpaqueFunction(function=start),
    ])
