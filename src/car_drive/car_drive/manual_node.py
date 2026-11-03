"""Foxglove Teleop button adapter; this topic is normalized input, not cmd_vel."""
import json
import time

import rclpy
from rcl_interfaces.msg import ParameterDescriptor
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.clock import Clock, ClockType
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.task import Future
from geometry_msgs.msg import Twist
from std_msgs.msg import Bool, Float64, String
from std_srvs.srv import SetBool, Trigger

from car_drive.manual_input import ManualInput


class ManualNode(Node):
    def __init__(self):
        super().__init__('manual_node')
        descriptor = ParameterDescriptor(read_only=True)

        def param(name, value):
            return self.declare_parameter(name, value, descriptor).value

        self.preview = param('preview', True)
        self.inputs = ManualInput(max_erpm=param('max_erpm', 1000.0),
                                  max_reverse_erpm=param('max_reverse_erpm', 0.0),
                                  input_timeout=param('input_timeout', .3),
                                  idle_timeout=param('idle_timeout', 15.0))
        initial_limit = min(param('initial_erpm_limit', 250.0),
                            max(self.inputs.max_erpm, self.inputs.max_reverse_erpm))
        success, message = self.inputs.set_speed_limit(initial_limit)
        if not success:
            raise ValueError(message)
        self.generation = 0
        self.busy = False
        self.core_status = {}
        self.last_action = None
        self.steering_target = 0.0
        self.client_group = ReentrantCallbackGroup()
        self.clock_steady = Clock(clock_type=ClockType.STEADY_TIME)
        self.drive = self.create_client(SetBool, '/drive/enable',
                                         callback_group=self.client_group)
        self.steer = self.create_client(SetBool, '/steering/enable',
                                         callback_group=self.client_group)
        self.drive_reset = self.create_client(Trigger, '/drive/reset_stop',
                                               callback_group=self.client_group)
        self.steer_reset = self.create_client(Trigger, '/steering/reset_stop',
                                               callback_group=self.client_group)
        self.speed_pub = self.create_publisher(Float64, '/drive/command_erpm', 1)
        self.steer_pub = self.create_publisher(Float64, '/steering/command', 1)
        self.stop_pub = self.create_publisher(Bool, '/drive/stop', 1)
        self.status_pub = self.create_publisher(String, '/manual/status', 1)
        self.create_subscription(Twist, '/manual/teleop', self.command, 1)
        self.create_subscription(Float64, '/manual/steering_target', self.select_steering, 1)
        self.create_subscription(Float64, '/manual/erpm_limit', self.set_speed_limit, 1)
        self.create_subscription(Bool, '/manual/enable_request',
                                 lambda msg: self.executor.create_task(self.button_enable(msg.data)), 1)
        self.create_subscription(Bool, '/manual/reset_stop_request',
                                 lambda msg: self.executor.create_task(self.button_reset())
                                 if msg.data else None, 1)
        self.create_subscription(Bool, '/drive/stop', self.stop, 1)
        self.create_subscription(String, '/drive/status',
                                 lambda msg: self.core_feedback('drive', msg), 1)
        self.create_subscription(String, '/steering/status',
                                 lambda msg: self.core_feedback('steering', msg), 1)
        self.create_service(SetBool, '/manual/enable', self.enable,
                            callback_group=self.client_group)
        self.create_service(Trigger, '/manual/reset_stop', self.reset_stop,
                            callback_group=self.client_group)
        self.create_timer(.05, self.tick, clock=self.clock_steady)
        self.create_timer(.2, self.status, clock=self.clock_steady)
        self.status()

    async def button_enable(self, state):
        result = await self.enable(SetBool.Request(data=state), SetBool.Response())
        self.last_action = {'success': result.success, 'message': result.message}
        self.status()

    async def button_reset(self):
        result = await self.reset_stop(Trigger.Request(), Trigger.Response())
        self.last_action = {'success': result.success, 'message': result.message}
        self.status()

    def core_feedback(self, kind, msg):
        self.core_status[kind] = json.loads(msg.data)
        state = self.core_status[kind]
        if self.inputs.enabled and (state.get('stop_latched') or state.get('fault_code')
                or state.get('state') in ('telemetry_lost', 'command_timeout')):
            self.generation += 1
            self.inputs.disable('core_' + state['state'])
            self.disarm_core()

    def command(self, msg):
        was_enabled = self.inputs.enabled
        # A selected steering position can be set before holding forward.
        # The release message clears it and centers the wheels.
        if msg.linear.x == 0 and msg.angular.z == 0:
            self.steering_target = 0.0
        steering = msg.angular.z if msg.angular.z else self.steering_target
        self.inputs.command(msg.linear.x, steering, time.monotonic(),
                            (msg.linear.y, msg.linear.z, msg.angular.x, msg.angular.y))
        if was_enabled and not self.inputs.enabled:
            self.generation += 1
            self.disarm_core()
        self.tick()

    def select_steering(self, msg):
        import math
        if not math.isfinite(msg.data):
            self.generation += 1
            self.inputs.disable('invalid_input')
            self.disarm_core()
        elif self.inputs.enabled:
            self.steering_target = max(-1.0, min(1.0, msg.data))
            # A stationary selection counts as operator input, without a
            # held-throttle deadman requirement. Idle timeout still applies.
            self.inputs.command(self.inputs.throttle, 0.0, time.monotonic())
        self.tick()

    def set_speed_limit(self, msg):
        success, message = self.inputs.set_speed_limit(msg.data)
        if not success and self.inputs.reason == 'invalid_limit':
            self.generation += 1
            self.disarm_core()
        self.last_action = {'success': success, 'message': message}
        self.tick()
        self.status()

    def stop(self, msg):
        if msg.data:
            self.generation += 1
            self.inputs.stop_latched = True
            self.inputs.disable('stop_latched')
            self.tick()
            self.disarm_core()

    def disarm_core(self):
        for client in (self.drive, self.steer):
            if client.service_is_ready():
                client.call_async(SetBool.Request(data=False))

    async def request(self, client, request, timeout=1.5):
        if not client.service_is_ready():
            raise RuntimeError('Drive/steering service is unavailable')
        future = client.call_async(request)

        def expired():
            if not future.done():
                client.remove_pending_request(future)
                future.set_exception(TimeoutError('Control service timed out'))

        timer = self.create_timer(timeout, expired, clock=self.clock_steady,
                                  callback_group=self.client_group)
        try:
            return await future
        finally:
            self.destroy_timer(timer)

    async def pause(self):
        future = Future()

        def resume():
            if not future.done():
                future.set_result(None)

        timer = self.create_timer(.1, resume, clock=self.clock_steady,
                                  callback_group=self.client_group)
        try:
            await future
        finally:
            self.destroy_timer(timer)

    async def enable(self, request, response):
        if not request.data:
            self.generation += 1
            self.inputs.disable()
            self.tick()
            self.disarm_core()
            response.success, response.message = True, 'Manual controls disabled'
            return response
        if self.busy or self.inputs.stop_latched:
            response.success, response.message = False, 'Reset stop first or wait for the current request'
            return response
        self.busy = True
        generation = self.generation
        self.inputs.disable('enabling')
        try:
            drive_requested = self.inputs.max_erpm > 0 or self.inputs.max_reverse_erpm > 0
            for client, state in ((self.drive, drive_requested), (self.steer, True)):
                result = await self.request(client, SetBool.Request(data=state))
                if not result.success:
                    raise RuntimeError(result.message)
                if generation != self.generation:
                    raise RuntimeError('Enable cancelled by stop/disable')
            if not self.inputs.enable(time.monotonic()):
                raise RuntimeError('Stop is latched')
            response.success = True
            response.message = ('Manual controls enabled; hold a direction button'
                                if drive_requested else 'Steering enabled; drive limit is zero')
        except Exception as error:
            self.inputs.disable('enable_failed')
            self.disarm_core()
            response.success, response.message = False, str(error)
        finally:
            self.busy = False
            self.tick()
            self.status()
        return response

    async def reset_stop(self, request, response):
        if self.busy:
            response.success, response.message = False, 'Wait for the current request'
            return response
        self.busy = True
        self.generation += 1
        generation = self.generation
        self.inputs.disable('resetting_stop')
        self.disarm_core()
        try:
            self.stop_pub.publish(Bool(data=False))
            await self.pause()
            for client in (self.drive_reset, self.steer_reset):
                result = await self.request(client, Trigger.Request())
                if not result.success or generation != self.generation:
                    raise RuntimeError('Stop reset failed or a new stop arrived')
            self.inputs.stop_latched = False
            self.inputs.disable()
            response.success, response.message = True, 'Stop reset; controls remain disabled'
        except Exception as error:
            response.success, response.message = False, str(error)
        finally:
            self.busy = False
            self.tick()
            self.status()
        return response

    def tick(self):
        was_enabled = self.inputs.enabled
        speed, steering = self.inputs.output(time.monotonic())
        if not self.inputs.enabled:
            self.steering_target = 0.0
        elif steering == 0:
            steering = self.steering_target
        if was_enabled and not self.inputs.enabled:
            self.generation += 1
            self.disarm_core()
        self.speed_pub.publish(Float64(data=float(speed)))
        self.steer_pub.publish(Float64(data=float(steering)))

    def status(self):
        self.status_pub.publish(String(data=json.dumps({
            'mode': 'preview' if self.preview else 'hardware',
            'enabled': self.inputs.enabled, 'state': self.inputs.reason,
            'stop_latched': self.inputs.stop_latched,
            'max_erpm': self.inputs.max_erpm,
            'max_reverse_erpm': self.inputs.max_reverse_erpm,
            'erpm_limit': self.inputs.speed_limit,
            'effective_forward_erpm': min(self.inputs.max_erpm, self.inputs.speed_limit),
            'effective_reverse_erpm': min(self.inputs.max_reverse_erpm, self.inputs.speed_limit),
            'throttle': self.inputs.throttle,
            'input_timeout_s': self.inputs.input_timeout,
            'idle_timeout_s': self.inputs.idle_timeout,
            'last_action': self.last_action,
            'selected_steering': self.steering_target,
            'drive': self.core_status.get('drive'),
            'steering': self.core_status.get('steering'),
        })))


def main(args=None):
    rclpy.init(args=args)
    node = None
    try:
        node = ManualNode()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    except RuntimeError:
        if rclpy.ok():
            raise
    finally:
        if node is not None:
            if rclpy.ok():
                node.inputs.disable('shutdown')
                node.tick()
                node.disarm_core()
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
