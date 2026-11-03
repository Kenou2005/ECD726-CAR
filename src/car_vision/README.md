# RealSense camera and remote dashboard

`camera_test` receives raw color and aligned depth and publishes frame counts
and center-pixel distance on `/camera_test`.

`h264_preview` uses GStreamer to encode the existing ROS color stream as
`foxglove_msgs/msg/CompressedVideo` on `/dashboard/color/h264`. It defaults to
640 pixels wide, at most 15 FPS, and a 600 kbit/s bitrate target. The current
Orin Nano uses CPU software encoding. This is a bandwidth target, not a hard
network limit; scene motion, detail, and keyframes change actual traffic.

H.264 uses baseline profile, no B frames or encoder lookahead, Annex B framing,
one access unit per message, and an IDR with SPS/PPS at least every 15 encoded
frames. New viewers can wait about a second for a keyframe. Encoding starts
only with a subscriber; stalls, disconnects, and dimension changes reset the
encoder. Source images older than one second are not repeated. Input queues
hold only the newest image, and encoder timeout recovery discards the old GOP.
The bridge uses reliable delivery with up to 30 frames of DDS history. A very
slow connection can still drop video frames or build a network backlog; H.264
over this WebSocket is not a WebRTC transport. Lower the bitrate/FPS if needed.
See [Foxglove's video schema](https://docs.foxglove.dev/docs/sdk/schemas/compressed-video).

`dashboard_preview` publishes JPEG display images from the newest available
frames. Color defaults to at most 10 FPS at 640 pixels wide; depth defaults to
at most 5 FPS at 320 pixels wide. JPEG quality defaults to 60. Each publisher
keeps one pending frame and only encodes while a subscriber is present. Old
source images are not repeated after the one-second freshness timeout.

The depth preview is a colored visualization: warm colors are near, cool colors
are far, and invalid depth is black before JPEG encoding. The default range is
0.2 to 3.0 metres. This JPEG is for viewing; use the original `16UC1`/`32FC1`
image topics for numeric depth, and `/camera_test` for center distance.
The camera's original streams and calibration are not modified by this node.

**Build inside the ROS container**

The existing container already has these dependencies installed. For a fresh
Jazzy container on Ubuntu 24.04, install the video dependencies first:

```bash
apt-get update
apt-get install -y ros-jazzy-foxglove-msgs python3-gi python3-gst-1.0 \
  gir1.2-gstreamer-1.0 gir1.2-gst-plugins-base-1.0 \
  gstreamer1.0-tools gstreamer1.0-plugins-base \
  gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly
```

`python3-gst-1.0` is an Ubuntu package without a matching rosdep key in the
current database. After installing it explicitly, resolve the remaining dependencies with:

```bash
rosdep install --from-paths src/car_vision --ignore-src --rosdistro jazzy \
  --skip-keys python3-gst-1.0 -y
```

Keep this container or reproduce these installations when recreating it.

```bash
source /opt/ros/jazzy/setup.bash
cd /ros2_ws
colcon build --packages-select car_vision
source install/setup.bash
```

**Run with the camera already started**

First stop any other Foxglove bridge using port 8765, then launch:

```bash
ros2 launch car_vision remote_dashboard.launch.py
```

This starts the H.264 and JPEG preview nodes and a Foxglove bridge. Its topic whitelist exposes
the compressed previews, status, calibration, transforms, and motor telemetry.
Raw camera image topics remain available inside ROS but are not sent by this
bridge. The bridge has a 64-message backlog so initial channel announcements
fit its control queue; setting this to one or two can disconnect clients.
A second bridge with the default whitelist can expose raw streams when
needed locally; do not run it on the same port.

Foxglove connects to `ws://100.98.124.67:8765` over Tailscale, or
`ws://10.17.78.70:8765` on the Jetson's local network. Use current addresses if
these change. In Image panels, select:

- Color (H.264): `/dashboard/color/h264`
- Color (JPEG fallback): `/dashboard/color/compressed`
- Depth: `/dashboard/depth/compressed`

Close the previous raw-depth panel. Select one color stream during normal use;
opening both encodes and transmits both. The JPEG preview topics are ordinary
`sensor_msgs/msg/CompressedImage` JPEG messages supported by
[Foxglove's Image panel](https://docs.foxglove.dev/docs/visualization/panels/image).
Use a Raw Messages panel for `/camera_test` or `/dashboard/status`.
The latter reports source freshness, frame counts, and compressed frame sizes.
`/dashboard/h264/status` reports H.264 source freshness, payload byte totals,
the most recent encoding time, and encoder failures.
Calibration is optional for plain Image display. Do not select the original
640x480 calibration for the resized 320x240 depth preview or enable rectification
on that preview.

**Adjust the remote display rate without changing camera capture**

```bash
ros2 launch car_vision remote_dashboard.launch.py \
  h264_fps:=10 h264_bitrate_kbps:=350 depth_fps:=3.0
```

For JPEG only, use `h264:=false`. `color_fps` and `jpeg_quality` control the
JPEG fallback; `h264_fps` and `h264_bitrate_kbps` control H.264 independently.
The camera must capture at least the requested preview rate.

The preview node can also run alone, alongside a separately configured bridge:

```bash
ros2 run car_vision dashboard_preview
```

For a separately configured bridge, run `ros2 run car_vision h264_preview`
as well and allow `/dashboard/color/h264` through its topic whitelist.

**Validate the codec without the camera**

```bash
apt-get install -y gstreamer1.0-libav
ROS_DOMAIN_ID=81 python3 -m pytest src/car_vision/test/test_h264_preview.py -q
```

Use an unused ROS domain for the synthetic-image tests so they do not publish
into a running camera's domain. Tests exercise actual GStreamer encoding and
decoding, access-unit/keyframe framing, idle behavior, freshness, and reconnects.

**Live comparison on this Jetson, 2026-10-08**

The camera captured 640x480 with a 15 FPS profile. Sequential local Foxglove
WebSocket subscriptions used the default JPEG cap of 10 FPS and H.264 cap of
15 FPS, with the depth JPEG enabled in both. Each measured interval was about
17 seconds after a three-second warmup. The scene was mostly stationary;
these are observed results, not guaranteed rates or bandwidth limits.

| Measurement | JPEG color | H.264 color |
| --- | ---: | ---: |
| Received color FPS | 8.94 | 13.40 |
| Color payload Mbps | 1.171 | 0.373 |
| Color + depth payload Mbps | 1.349 | 0.544 |
| Combined preview-node CPU, percent of one core | 26.88 | 59.82 |
| Median camera timestamp to local bridge receipt, ms | 122.76 | 97.20 |

CPU totals include both preview processes, including idle color subscriptions
and the depth JPEG, but exclude the camera, bridge, and test decoder. H.264
encoding took about 15.6 ms per frame (median of once-per-second samples).
All 265 H.264 frames received during the full 20-second session decoded;
keyframes included the required parameter sets and encoder failures stayed zero.
All three codec/lifecycle tests and targeted ament_flake8 checks passed.

The local receipt timing includes the camera's reported timestamp and local ROS
delivery. It does **not** measure internet transit, Windows decoding, or display
delay. Tailscale viewing still needs a visual check on the remote computer.
The reduction was about 68% for color payload and 60% with the depth preview.
Moving scenes can require more bandwidth or show more compression artifacts.
