"""Publish small JPEG previews for viewing a RealSense over a remote link."""

import json
import math
import time

import cv2
from cv_bridge import CvBridge, CvBridgeError
import numpy as np
from rcl_interfaces.msg import ParameterDescriptor
import rclpy
from rclpy.clock import Clock, ClockType
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CompressedImage, Image
from std_msgs.msg import String


def resize_preview(frame, max_width, interpolation):
    """Preserve aspect ratio and never enlarge the source image."""
    height, width = frame.shape[:2]
    if width <= max_width:
        return frame
    new_height = max(1, round(height * max_width / width))
    return cv2.resize(frame, (max_width, new_height), interpolation=interpolation)


def depth_visualization(frame, encoding, max_width, near_m, far_m):
    """Create a display image; raw depth remains on the original ROS topic."""
    if encoding not in ('16UC1', '32FC1'):
        raise ValueError('Unsupported depth encoding: ' + encoding)
    frame = resize_preview(frame, max_width, cv2.INTER_NEAREST)
    meters = frame.astype(np.float32)
    if encoding == '16UC1':
        meters *= 0.001
    valid = np.isfinite(meters) & (meters > 0)
    safe = np.where(valid, meters, far_m)
    scaled = np.clip((far_m - safe) / (far_m - near_m), 0.0, 1.0)
    colors = cv2.applyColorMap((scaled * 255).astype(np.uint8), cv2.COLORMAP_TURBO)
    colors[~valid] = 0
    return colors


class DashboardPreview(Node):
    """Keep only the newest frame and encode only when a viewer subscribes."""

    def __init__(self):
        super().__init__('dashboard_preview')
        readonly = ParameterDescriptor(read_only=True)

        def param(name, default):
            return self.declare_parameter(name, default, readonly).value

        self.rates = {'color': param('color_fps', 10.0), 'depth': param('depth_fps', 5.0)}
        self.widths = {'color': param('color_width', 640), 'depth': param('depth_width', 320)}
        self.quality = param('jpeg_quality', 60)
        self.near_m = param('depth_min_m', 0.2)
        self.far_m = param('depth_max_m', 3.0)
        self.stale_seconds = param('stale_seconds', 1.0)
        numeric = (*self.rates.values(), self.near_m, self.far_m, self.stale_seconds)
        if not all(math.isfinite(value) for value in numeric):
            raise ValueError('Preview rates and ranges must be finite')
        if any(rate <= 0 or rate > 30 for rate in self.rates.values()):
            raise ValueError('Preview rates must be greater than zero and at most 30 FPS')
        if any(width <= 0 for width in self.widths.values()) or not 1 <= self.quality <= 100:
            raise ValueError('Widths must be positive and JPEG quality must be 1 through 100')
        if self.near_m < 0 or self.far_m <= self.near_m or self.stale_seconds <= 0:
            raise ValueError('Depth range and stale timeout are invalid')
        self.bridge = CvBridge()
        self.latest = {}
        self.sequence = {'color': 0, 'depth': 0}
        self.last_sent = {'color': -math.inf, 'depth': -math.inf}
        self.sent_sequence = {'color': 0, 'depth': 0}
        self.counts = {'color': 0, 'depth': 0}
        self.bytes_per_frame = {'color': 0, 'depth': 0}
        self.publishers_by_kind = {
            kind: self.create_publisher(
                CompressedImage, '/dashboard/' + kind + '/compressed', 1)
            for kind in self.rates}
        self.status_pub = self.create_publisher(String, '/dashboard/status', 1)
        self.subscriptions_by_kind = [
            self.create_subscription(
                Image, '/camera/camera/color/image_raw',
                lambda msg: self.receive('color', msg), qos_profile_sensor_data),
            self.create_subscription(
                Image, '/camera/camera/aligned_depth_to_color/image_raw',
                lambda msg: self.receive('depth', msg), qos_profile_sensor_data),
        ]
        self.steady_clock = Clock(clock_type=ClockType.STEADY_TIME)
        self.create_timer(1.0 / max(self.rates.values()), self.publish_previews,
                          clock=self.steady_clock)
        self.create_timer(1.0, self.publish_status, clock=self.steady_clock)
        self.get_logger().info(
            'Remote previews ready: color /dashboard/color/compressed; '
            'depth /dashboard/depth/compressed. Depth preview is a colored visualization.')

    def receive(self, kind, message):
        self.sequence[kind] += 1
        self.latest[kind] = (message, self.sequence[kind], time.monotonic())

    def publish_previews(self):
        now = time.monotonic()
        for kind, publisher in self.publishers_by_kind.items():
            latest = self.latest.get(kind)
            if latest is None or publisher.get_subscription_count() == 0:
                continue
            message, sequence, received_at = latest
            if now - received_at > self.stale_seconds:
                continue
            if sequence == self.sent_sequence[kind]:
                continue
            if now - self.last_sent[kind] < 1.0 / self.rates[kind] - 0.005:
                continue
            try:
                if kind == 'color':
                    frame = self.bridge.imgmsg_to_cv2(message, 'bgr8')
                    frame = resize_preview(frame, self.widths[kind], cv2.INTER_AREA)
                else:
                    frame = self.bridge.imgmsg_to_cv2(message, 'passthrough')
                    frame = depth_visualization(
                        frame, message.encoding, self.widths[kind], self.near_m, self.far_m)
                success, jpeg = cv2.imencode(
                    '.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, self.quality])
                if not success:
                    raise ValueError('JPEG encoding failed')
            except (CvBridgeError, cv2.error, ValueError) as error:
                self.get_logger().error(str(error), throttle_duration_sec=5.0)
                continue
            output = CompressedImage()
            output.header = message.header
            output.format = 'jpeg'
            output.data = jpeg.tobytes()
            publisher.publish(output)
            self.last_sent[kind] = now
            self.sent_sequence[kind] = sequence
            self.counts[kind] += 1
            self.bytes_per_frame[kind] = len(output.data)

    def publish_status(self):
        now = time.monotonic()
        fresh = {}
        for kind in self.rates:
            latest = self.latest.get(kind)
            fresh[kind] = latest is not None and now - latest[2] <= self.stale_seconds
        self.status_pub.publish(String(data=json.dumps({
            'frames_published': self.counts,
            'bytes_per_frame': self.bytes_per_frame,
            'configured_fps': self.rates,
            'fresh': fresh,
            'depth_preview_range_m': [self.near_m, self.far_m],
        })))


def main(args=None):
    rclpy.init(args=args)
    node = None
    try:
        node = DashboardPreview()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node is not None:
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
