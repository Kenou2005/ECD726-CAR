"""Exercise the real codec and ROS preview lifecycle with synthetic images."""

import re
import time

from cv_bridge import CvBridge
from foxglove_msgs.msg import CompressedVideo
import numpy as np
import pytest
import rclpy
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image

from car_vision.h264_preview import H264Encoder, H264Preview  # noqa: I100
from gi.repository import Gst


def nal_types(data):
    """Extract Annex B NAL types while accepting three- and four-byte prefixes."""
    return [part[0] & 31 for part in re.split(b'\x00\x00\x00?\x01', data) if part]


@pytest.mark.parametrize('width,height', [(160, 120), (640, 480)])
def test_access_units_and_decoder(width, height):
    """Check framing, repeated parameter sets, and immediate frame decoding."""
    encoder = H264Encoder(width, height)
    decoder = Gst.parse_launch(
        'appsrc name=source format=time '
        'caps=video/x-h264,stream-format=byte-stream,alignment=au '
        '! h264parse ! avdec_h264 max-threads=1 ! videoconvert ! video/x-raw,format=BGR '
        '! appsink name=sink sync=false')
    decoder.set_state(Gst.State.PLAYING)
    try:
        for index in range(32):
            image = np.full((height, width, 3), 30, dtype=np.uint8)
            image[20:60, index * 2:index * 2 + 40] = (10, 180, 240)
            data = encoder.encode(image)
            types = nal_types(data)
            assert types.count(9) == 1  # One access unit per ROS message.
            assert 1 in types or 5 in types
            if index % 15 == 0:
                assert {5, 7, 8} <= set(types)  # IDR plus both parameter sets.
            buffer = Gst.Buffer.new_allocate(None, len(data), None)
            buffer.fill(0, data)
            buffer.pts = index * Gst.SECOND // 15
            decoder.get_by_name('source').emit('push-buffer', buffer)
            sample = decoder.get_by_name('sink').emit('try-pull-sample', Gst.SECOND)
            assert sample is not None  # No lookahead or delayed B frames.
            caps = sample.get_caps().get_structure(0)
            assert (caps.get_value('width'), caps.get_value('height')) == (width, height)
    finally:
        encoder.close()
        decoder.set_state(Gst.State.NULL)


def test_preview_idle_stale_resume_and_reconnect():
    """Keep output fresh and begin each new viewing session on a keyframe."""
    # Run this test in a separate ROS_DOMAIN_ID from the actual camera.
    rclpy.init(args=[])
    preview = H264Preview()
    peer = Node('h264_test_peer')
    executor = SingleThreadedExecutor()
    executor.add_node(preview)
    executor.add_node(peer)
    publisher = peer.create_publisher(Image, '/camera/camera/color/image_raw',
                                      qos_profile_sensor_data)
    bridge = CvBridge()
    received = []
    serial = 0

    def run(seconds, feed=False, until=None):
        nonlocal serial
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if feed:
                image = bridge.cv2_to_imgmsg(np.zeros((120, 160, 3), np.uint8), 'bgr8')
                serial += 1
                image.header.stamp.sec = serial
                image.header.frame_id = 'test_optical'
                publisher.publish(image)
            executor.spin_once(timeout_sec=0.01)
            if until is not None and until():
                return

    try:
        run(0.4, feed=True)
        assert preview.frames == 0
        assert preview.encoder is None
        subscription = peer.create_subscription(
            CompressedVideo, '/dashboard/color/h264', received.append, 15)
        run(4, feed=True, until=lambda: len(received) >= 5)
        assert len(received) >= 5
        assert {5, 7, 8} <= set(nal_types(bytes(received[0].data)))
        assert all(message.format == 'h264' and message.frame_id == 'test_optical'
                   and 0 < message.timestamp.sec <= serial for message in received)
        run(1.3)
        assert preview.encoder is None
        count = len(received)
        run(0.2)
        assert len(received) == count  # Stale input is never repeated.
        run(3, feed=True, until=lambda: len(received) > count)
        assert len(received) > count
        assert 5 in nal_types(bytes(received[count].data))  # Resume on an IDR.
        peer.destroy_subscription(subscription)
        run(0.6, feed=True)
        assert preview.encoder is None
        received.clear()
        peer.create_subscription(CompressedVideo, '/dashboard/color/h264', received.append, 15)
        run(3, feed=True, until=lambda: bool(received))
        assert received
        assert {5, 7, 8} <= set(nal_types(bytes(received[0].data)))
        assert preview.failures == 0
    finally:
        executor.shutdown()
        preview.destroy_node()
        peer.destroy_node()
        rclpy.shutdown()
