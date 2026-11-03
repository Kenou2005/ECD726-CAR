"""Receive D435i color and aligned depth images for the car vision program."""

import math
import time

from cv_bridge import CvBridge, CvBridgeError
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from std_msgs.msg import String


class CameraTestNode(Node):
    """Keep the latest frames and publish a one-second camera status."""

    def __init__(self):
        super().__init__('camera_test')
        self.declare_parameter(
            'color_topic', '/camera/camera/color/image_raw')
        self.declare_parameter(
            'depth_topic',
            '/camera/camera/aligned_depth_to_color/image_raw')
        self.bridge = CvBridge()
        self.color_frame = None
        self.depth_frame = None
        self.depth_scale = 0.001
        self.color_received_at = None
        self.depth_received_at = None
        self.color_count = 0
        self.depth_count = 0
        self.publisher = self.create_publisher(String, 'camera_test', 10)
        self.color_subscription = self.create_subscription(
            Image, self.get_parameter('color_topic').value,
            self.receive_color, qos_profile_sensor_data)
        self.depth_subscription = self.create_subscription(
            Image, self.get_parameter('depth_topic').value,
            self.receive_depth, qos_profile_sensor_data)
        self.timer = self.create_timer(1.0, self.publish_message)

    def receive_color(self, message):
        """Convert RGB images to OpenCV's BGR array format."""
        try:
            frame = self.bridge.imgmsg_to_cv2(message, 'bgr8')
        except CvBridgeError as error:
            self.get_logger().error(
                f'Color conversion failed: {error}', throttle_duration_sec=5.0)
            return
        self.color_frame = frame
        self.color_received_at = time.monotonic()
        self.color_count += 1

    def receive_depth(self, message):
        """Retain depth units: 16UC1 is millimeters, 32FC1 is meters."""
        if message.encoding not in ('16UC1', '32FC1'):
            self.get_logger().error(
                f'Unsupported depth encoding: {message.encoding}',
                throttle_duration_sec=5.0)
            return
        try:
            frame = self.bridge.imgmsg_to_cv2(message, 'passthrough')
        except CvBridgeError as error:
            self.get_logger().error(
                f'Depth conversion failed: {error}', throttle_duration_sec=5.0)
            return
        self.depth_frame = frame
        self.depth_scale = 0.001 if message.encoding == '16UC1' else 1.0
        self.depth_received_at = time.monotonic()
        self.depth_count += 1

    def publish_message(self):
        """Report received frames, avoiding stale or invalid distances."""
        now = time.monotonic()
        missing = []
        for name, received_at in (
                ('color', self.color_received_at),
                ('depth', self.depth_received_at)):
            if received_at is None or now - received_at > 3.0:
                missing.append(name)
        if missing:
            status = 'Waiting for fresh images: ' + ', '.join(missing)
            self.get_logger().warning(status, throttle_duration_sec=5.0)
        else:
            color_height, color_width = self.color_frame.shape[:2]
            depth_height, depth_width = self.depth_frame.shape[:2]
            value = float(self.depth_frame[
                depth_height // 2, depth_width // 2]) * self.depth_scale
            distance = (
                f'{value:.3f} m' if math.isfinite(value) and value > 0.0
                else 'unavailable (invalid center pixel)')
            status = (
                f'Color {color_width}x{color_height} '
                f'({self.color_count} frames); '
                f'depth {depth_width}x{depth_height} '
                f'({self.depth_count} frames); center depth: {distance}')
            self.get_logger().info(status)
        message = String()
        message.data = status
        self.publisher.publish(message)


def main(args=None):
    """Run until interrupted and release ROS resources."""
    rclpy.init(args=args)
    node = CameraTestNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
