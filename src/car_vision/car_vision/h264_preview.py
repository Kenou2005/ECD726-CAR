"""Encode the latest ROS color image for Foxglove using GStreamer."""

import json
import math
import time

import cv2
from cv_bridge import CvBridge, CvBridgeError
from foxglove_msgs.msg import CompressedVideo
import gi
import numpy as np
from rcl_interfaces.msg import ParameterDescriptor
import rclpy
from rclpy.clock import Clock, ClockType
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Image
from std_msgs.msg import String

gi.require_version('Gst', '1.0')
gi.require_version('GstApp', '1.0')
from gi.repository import GLib, Gst, GstApp  # noqa: E402,F401,I100


class H264Encoder:
    """Encode one access unit at a time, without accumulating pending frames."""

    def __init__(self, width, height, fps=15, bitrate_kbps=600):
        """Start a baseline encoder with one-second keyframe intervals."""
        if width < 4 or width % 4 or height < 2 or height % 2:
            raise ValueError('BGR width must be a multiple of four and I420 height even')
        Gst.init(None)
        self.pipeline = Gst.parse_launch(
            'appsrc name=source is-live=true format=time block=false max-buffers=1 '
            f'caps=video/x-raw,format=BGR,width={width},height={height},framerate={fps}/1 '
            '! videoconvert ! video/x-raw,format=I420 '
            '! x264enc tune=zerolatency speed-preset=veryfast threads=2 '
            f'bitrate={bitrate_kbps} key-int-max={fps} '
            'bframes=0 cabac=false byte-stream=true aud=true vbv-buf-capacity=100 '
            '! video/x-h264,profile=baseline '
            '! h264parse config-interval=-1 '
            '! video/x-h264,stream-format=byte-stream,alignment=au '
            '! appsink name=sink sync=false max-buffers=1 drop=false')
        self.source = self.pipeline.get_by_name('source')
        self.sink = self.pipeline.get_by_name('sink')
        self.bus = self.pipeline.get_bus()
        self.duration = Gst.SECOND // fps
        self.sequence = 0
        self.shape = (height, width, 3)
        if self.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            self.close()
            raise RuntimeError('GStreamer could not start the H.264 encoder')

    def encode(self, frame):
        """Return one Annex B frame, or fail so the caller can reset the GOP."""
        if frame.shape != self.shape or frame.dtype != np.uint8:
            raise ValueError('Encoder input must match its configured BGR8 dimensions')
        raw = np.ascontiguousarray(frame).tobytes()
        buffer = Gst.Buffer.new_allocate(None, len(raw), None)
        buffer.fill(0, raw)
        buffer.pts = self.sequence * self.duration
        buffer.dts = buffer.pts
        buffer.duration = self.duration
        self.sequence += 1
        if self.source.emit('push-buffer', buffer) != Gst.FlowReturn.OK:
            raise RuntimeError('GStreamer rejected the source frame')
        # Zerolatency produces one output for each input. Never push another
        # frame until this one finishes; discard the pipeline after a timeout.
        sample = self.sink.emit('try-pull-sample', 150 * Gst.MSECOND)
        error = self.bus.timed_pop_filtered(0, Gst.MessageType.ERROR)
        if error is not None:
            detail, debug = error.parse_error()
            raise RuntimeError(f'GStreamer: {detail.message}; {debug}')
        if sample is None:
            raise RuntimeError('H.264 encoding exceeded the 150 ms timeout')
        output = sample.get_buffer()
        return output.extract_dup(0, output.get_size())

    def close(self):
        """Stop streaming threads before releasing the encoder."""
        self.pipeline.set_state(Gst.State.NULL)


class H264Preview(Node):
    """Publish live H.264 video only while a viewer is subscribed."""

    def __init__(self):
        """Create lazy video output and a newest-frame input subscription."""
        super().__init__('h264_preview')
        readonly = ParameterDescriptor(read_only=True)

        def param(name, default):
            return self.declare_parameter(name, default, readonly).value

        self.fps = param('fps', 15)
        self.width = param('width', 640)
        self.bitrate = param('bitrate_kbps', 600)
        self.stale_seconds = param('stale_seconds', 1.0)
        if not 1 <= self.fps <= 30 or self.width < 4 or self.bitrate < 1:
            raise ValueError('FPS must be 1..30; width >= 4; bitrate_kbps > 0')
        if not math.isfinite(self.stale_seconds) or self.stale_seconds <= 0:
            raise ValueError('stale_seconds must be finite and positive')
        self.bridge = CvBridge()
        self.encoder = None
        self.latest = None
        self.sequence = 0
        self.sent_sequence = 0
        self.subscriber_count = 0
        self.retry_at = 0.0
        self.last_sent = -math.inf
        self.frames = 0
        self.total_bytes = 0
        self.encode_ms = 0.0
        self.failures = 0
        # Reliable delivery and a one-second DDS history reduce missing delta
        # frames. Every second an IDR with SPS/PPS permits a new viewer to join.
        self.video_pub = self.create_publisher(
            CompressedVideo, '/dashboard/color/h264', self.fps)
        self.status_pub = self.create_publisher(String, '/dashboard/h264/status', 1)
        input_qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.subscription = self.create_subscription(
            Image, '/camera/camera/color/image_raw', self.receive, input_qos)
        steady = Clock(clock_type=ClockType.STEADY_TIME)
        self.create_timer(1.0 / self.fps, self.publish_video, clock=steady)
        self.create_timer(1.0, self.publish_status, clock=steady)
        self.get_logger().info(
            f'H.264 ready: /dashboard/color/h264; {self.fps} FPS, '
            f'{self.bitrate} kbit/s target, CPU x264 encoder')

    def receive(self, message):
        """Replace the pending source image."""
        self.sequence += 1
        self.latest = (message, self.sequence, time.monotonic())
        # Encode on image arrival so a 15 Hz timer cannot beat against the
        # camera's own 15 Hz clock and unnecessarily skip source frames.
        self.publish_video()

    def reset_encoder(self):
        """Discard codec history so the next frame is independently decodable."""
        if self.encoder is not None:
            self.encoder.close()
            self.encoder = None

    def publish_video(self):
        """Encode one fresh frame, resetting on stalls or viewer changes."""
        now = time.monotonic()
        count = self.video_pub.get_subscription_count()
        if count != self.subscriber_count:
            self.reset_encoder()
            self.subscriber_count = count
        if not count or self.latest is None:
            return
        message, sequence, received_at = self.latest
        if now - received_at > self.stale_seconds:
            self.reset_encoder()
            return
        if (sequence == self.sent_sequence or now < self.retry_at
                or now - self.last_sent < 1.0 / self.fps - 0.005):
            return
        try:
            frame = self.bridge.imgmsg_to_cv2(message, 'bgr8')
            height, width = frame.shape[:2]
            scale = min(1.0, self.width / width)
            # GStreamer BGR rows are aligned to four bytes; I420 requires
            # even dimensions. Keep the submitted byte layout unambiguous.
            size = (max(4, int(width * scale) // 4 * 4),
                    max(2, int(height * scale) // 2 * 2))
            if size != (width, height):
                frame = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
            if self.encoder is not None and self.encoder.shape != frame.shape:
                self.reset_encoder()
            if self.encoder is None:
                self.encoder = H264Encoder(*size, self.fps, self.bitrate)
            started = time.monotonic()
            data = self.encoder.encode(frame)
            self.encode_ms = (time.monotonic() - started) * 1000
            if time.monotonic() - received_at > self.stale_seconds:
                self.reset_encoder()
                return
            output = CompressedVideo()
            output.timestamp = message.header.stamp
            output.frame_id = message.header.frame_id
            output.format = 'h264'
            output.data = data
            self.video_pub.publish(output)
            self.frames += 1
            self.total_bytes += len(data)
            self.sent_sequence = sequence
            self.last_sent = now
        except (CvBridgeError, cv2.error, ValueError, RuntimeError, GLib.Error) as error:
            self.failures += 1
            self.reset_encoder()
            self.retry_at = time.monotonic() + 1.0
            self.get_logger().error(str(error), throttle_duration_sec=5.0)

    def publish_status(self):
        """Report freshness, encoding time, and cumulative payload counters."""
        fresh = self.latest is not None and (
            time.monotonic() - self.latest[2] <= self.stale_seconds)
        self.status_pub.publish(String(data=json.dumps({
            'fresh': fresh, 'frames_published': self.frames,
            'bytes_published': self.total_bytes, 'last_encode_ms': self.encode_ms,
            'configured_fps': self.fps, 'target_bitrate_kbps': self.bitrate,
            'encoder_active': self.encoder is not None, 'failures': self.failures,
        })))

    def destroy_node(self):
        """Stop GStreamer streaming threads before destroying ROS resources."""
        self.reset_encoder()
        return super().destroy_node()


def main(args=None):
    """Run the preview until ROS or the operator stops it."""
    rclpy.init(args=args)
    node = None
    try:
        node = H264Preview()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node is not None:
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
