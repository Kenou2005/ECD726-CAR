"""Normalized steering: positive left, negative right; preview by default."""

import json
import time

import rclpy
from rcl_interfaces.msg import ParameterDescriptor
from rclpy.clock import Clock, ClockType
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import Bool, Float64, String
from std_srvs.srv import SetBool, Trigger

from car_drive.steering_guard import SteeringGuard


class SteeringNode(Node):
    def __init__(self):
        super().__init__('steering_node')
        readonly = ParameterDescriptor(read_only=True)

        def param(name, default):
            return self.declare_parameter(name, default, readonly).value

        self.preview = param('preview', True)
        self.guard = SteeringGuard(
            center=param('center', .5), left=param('left', .45),
            right=param('right', .55), calibrated=param('calibrated', False),
            command_timeout=param('command_timeout', .5),
            telemetry_timeout=param('telemetry_timeout', 1.0),
            require_telemetry=not self.preview)
        self.create_subscription(Float64, '/steering/command', self.command, 1)
        self.create_subscription(Bool, '/drive/stop', self.stop, 1)
        self.create_service(SetBool, '/steering/enable', self.enable)
        self.create_service(Trigger, '/steering/reset_stop', self.reset_stop)
        topic = ('/steering/preview/servo_position' if self.preview
                 else '/drive/vesc/commands/servo/position')
        self.servo_pub = self.create_publisher(Float64, topic, 1)
        self.status_pub = self.create_publisher(String, '/steering/status', 1)
        if not self.preview:
            from vesc_msgs.msg import VescStateStamped
            self.create_subscription(VescStateStamped, '/drive/vesc/sensors/core',
                                     self.telemetry, 1)
        steady_clock = Clock(clock_type=ClockType.STEADY_TIME)
        self.create_timer(.02, self.tick, clock=steady_clock)
        self.create_timer(.5, self.status, clock=steady_clock)
        self.status()
        self.get_logger().info('Steering starts DISABLED; positive command means left.')

    def command(self, msg):
        self.guard.command(msg.data, time.monotonic())
        self.tick()

    def telemetry(self, msg):
        self.guard.telemetry(time.monotonic(), msg.state.fault_code)
        self.tick()

    def stop(self, msg):
        self.guard.set_stop(msg.data)
        self.tick()

    def reset_stop(self, request, response):
        response.success, response.message = self.guard.reset_stop()
        self.tick()
        return response

    def enable(self, request, response):
        if request.data:
            response.success, response.message = self.guard.enable(time.monotonic())
        else:
            self.guard.disarm()
            response.success, response.message = True, 'Steering disabled'
        self.tick()
        self.status()
        return response

    def tick(self):
        position = self.guard.position(time.monotonic())
        if position is not None:
            self.servo_pub.publish(Float64(data=position))

    def status(self):
        self.status_pub.publish(String(data=json.dumps({
            'mode': 'preview' if self.preview else 'hardware',
            'enabled': self.guard.armed, 'state': self.guard.reason,
            'calibrated': self.guard.calibrated,
            'center': self.guard.center, 'left': self.guard.left,
            'right': self.guard.right, 'stop_latched': self.guard.stop_latched,
            'fault_code': self.guard.fault_code,
        })))


def main(args=None):
    rclpy.init(args=args)
    node = None
    try:
        node = SteeringNode()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    except RuntimeError:
        if rclpy.ok():
            raise
    finally:
        if node is not None:
            if rclpy.ok():
                node.guard.disarm('shutdown')
                node.tick()
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
