"""ROS adapter for the motor guard; preview never opens a serial device."""

import json
import time

import rclpy
from rcl_interfaces.msg import ParameterDescriptor
from rclpy.clock import Clock, ClockType
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import Bool, Float64, String
from std_srvs.srv import SetBool, Trigger

from car_drive.guard import DriveGuard


class DriveNode(Node):
    """Propulsion commands in ERPM, with explicit enable and watchdogs."""

    def __init__(self):
        super().__init__('drive_node')
        readonly = ParameterDescriptor(read_only=True)

        def param(name, default):
            return self.declare_parameter(name, default, readonly).value

        self.preview = param('preview', True)
        self.guard = DriveGuard(
            max_erpm=param('max_erpm', 0.0),
            max_reverse_erpm=param('max_reverse_erpm', 0.0),
            command_timeout=param('command_timeout', 0.5),
            telemetry_timeout=param('telemetry_timeout', 1.0),
            require_telemetry=not self.preview,
        )
        qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                         durability=DurabilityPolicy.VOLATILE)
        self.create_subscription(Float64, '/drive/command_erpm', self.command, qos)
        self.create_subscription(Bool, '/drive/stop', self.stop, qos)
        self.create_service(SetBool, '/drive/enable', self.enable)
        self.create_service(Trigger, '/drive/reset_stop', self.reset_stop)
        prefix = '/drive/preview' if self.preview else '/drive/vesc/commands/motor'
        self.speed_pub = self.create_publisher(Float64, prefix + '/speed', qos)
        self.current_pub = self.create_publisher(Float64, prefix + '/current', qos)
        self.status_pub = self.create_publisher(String, '/drive/status', qos)
        self.target_pub = self.create_publisher(Float64, '/drive/target_erpm', qos)
        self.telemetry_sub = None
        if not self.preview:
            from vesc_msgs.msg import VescStateStamped
            self.telemetry_sub = self.create_subscription(
                VescStateStamped, '/drive/vesc/sensors/core', self.telemetry, qos)
        # Watchdogs keep running if ROS simulation time is paused.
        self.steady_clock = Clock(clock_type=ClockType.STEADY_TIME)
        self.create_timer(0.02, self.tick, clock=self.steady_clock)
        self.create_timer(0.5, self.status, clock=self.steady_clock)
        self.last_reason = None
        self.tick()
        mode = 'PREVIEW' if self.preview else 'HARDWARE'
        self.get_logger().info(
            f'Drive started DISABLED in {mode} mode; '
            'zero commands release current (coast).')

    def command(self, msg):
        self.guard.command(msg.data, time.monotonic())
        self.tick()

    def telemetry(self, msg):
        self.guard.telemetry(time.monotonic(), msg.state.fault_code)
        self.tick()

    def stop(self, msg):
        self.guard.set_stop(msg.data)
        self.tick()

    def enable(self, request, response):
        if request.data:
            response.success, response.message = self.guard.enable(time.monotonic())
        else:
            self.guard.disarm()
            response.success, response.message = True, 'Drive disabled; current released'
        self.tick()
        return response

    def reset_stop(self, request, response):
        response.success, response.message = self.guard.reset_stop()
        self.tick()
        return response

    def tick(self):
        output = self.guard.output(time.monotonic())
        if output.mode == 'speed':
            self.speed_pub.publish(Float64(data=output.erpm))
        else:
            # Speed PID at zero may brake. Zero CURRENT is the release command.
            self.current_pub.publish(Float64(data=0.0))
        self.target_pub.publish(Float64(data=output.erpm))
        if self.last_reason != self.guard.reason:
            self.last_reason = self.guard.reason
            self.get_logger().info('Drive state: ' + self.guard.reason)
            self.status()

    def status(self):
        self.status_pub.publish(String(data=json.dumps({
            'mode': 'preview' if self.preview else 'hardware',
            'enabled': self.guard.armed,
            'state': self.guard.reason,
            'stop_latched': self.guard.stop_latched,
            'controller_ready': (
                None if self.preview else self.guard.telemetry_ready(time.monotonic())),
            'fault_code': self.guard.fault_code,
            'target_erpm': self.guard.target_erpm,
            'max_erpm': self.guard.max_erpm,
            'max_reverse_erpm': self.guard.max_reverse_erpm,
        })))


def main(args=None):
    rclpy.init(args=args)
    node = None
    try:
        node = DriveNode()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    except RuntimeError:
        if rclpy.ok():
            raise
    finally:
        if node is not None:
            # Best effort only: firmware timeout must cover process/power loss.
            if rclpy.ok():
                node.guard.disarm('shutdown')
                node.tick()
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
