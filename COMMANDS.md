# Jetson and ROS command reference

Updated 2026-11-10 with the live Hokuyo UST-10LX test and Foxglove display setup.
Workspace: `/home/Waterway/ros2_ws`. A plain-text copy is saved as `COMMANDS.txt`.
ROS 2 Jazzy is installed in Docker containers, not directly on the Jetson host.

## Hokuyo UST-10LX LiDAR

Live scans and Foxglove delivery were verified at approximately 40 Hz on
2026-11-10. Mounting transforms and obstacle coverage remain to be checked.
See [LiDAR setup](docs/LIDAR_SETUP.md) for separate power, Ethernet-switch/subnet
configuration, mounting and the full Foxglove guide. These commands run on the
Jetson host, from the repository root. They do not start drive nodes or change
network settings.

```bash
# Prepare the image now, with no hardware or ROS processes started
bash tools/start_lidar.sh --build-only

# Later: after power, Ethernet and sensor reachability are verified
bash tools/start_lidar.sh --ip 192.168.0.10

# Alongside the existing hardware manual dashboard (same ROS domain)
bash tools/start_lidar.sh --no-viewer --domain 0

# Stop only the LiDAR session (or press Ctrl+C in its launch terminal)
docker stop ros2-lidar
```

Use only one of the two startup commands at a time. For the standalone viewer,
connect Foxglove to the printed WebSocket URL and add a 3D panel. In that panel's
settings, **enable `/scan` under Topics first**, then select `laser` as the fixed
and display frame. If the frame selector is empty, enable the scan before
reopening it. For a clearer display, switch to the top-down 2D view, increase
point size to 3–4 pixels and save the layout. More display settings are in
`docs/LIDAR_SETUP.md`.

The default sensor address is `192.168.0.10:10940`; an existing unit may have
been reconfigured. The sensor and host need compatible IP addresses even when
connected to the same switch.

The live test used temporary `192.168.0.20/24` on the Jetson's `enP8p1s0`
interface to reach the sensor. This address is lost after reboot/network
reconfiguration. If it is missing, follow the network setup in
`docs/LIDAR_SETUP.md` before starting the driver; the helper does not add it.

## New Jetson: one-time VESC Tool setup

Before the first hardware-driving session on a new Jetson, follow
[Install the VESC Tool container](docs/VESC_TOOL_SETUP.md). It provides the
dependency-image build, pinned VESC Tool 7.00 source build, USB/workspace mounts,
headless checks and troubleshooting. Installing the tool does not update
controller firmware or change saved calibration.

From the repository root, the dependency-image build starts with:

```bash
docker build -f docker/vesc-tool.Dockerfile \
  -t waterway/vesc-tool-runtime:7.00 docker
```

This image alone is not the completed installation: continue with the source,
container-creation and compilation steps in `docs/VESC_TOOL_SETUP.md`. Existing
working tool containers can be reused after verifying their mounts and binary.

## Start here: from stopped to manual driving

### 1. Connect and power the hardware

- Power the VESC from the motor battery and connect its USB serial cable to
  the Jetson. Continue initial checks with all driven wheels raised and clear.
- Connect the Windows computer and Jetson through Tailscale.
- Disconnect Windows VESC Tool and stop its USB/TCP bridge before ROS takes
  the VESC connection. The `vesc-firmware-tools` container may remain idle;
  the manual helper uses it to manage servo output and restore settings.
- The RealSense camera is optional for manual driving. Connect it by USB 3
  if you want the dashboard image; its startup is in step 4 below.

In **Windows PowerShell**, open the Jetson terminal:

```powershell
ssh Waterway@100.98.124.67
```

### 2. Start manual driving — Jetson terminal 1

If a manual session is already running, use it or stop it before starting
another. Check with `docker ps`. For a session started in the background:

```bash
docker stop ros2-manual
```

Allow its host helper to finish restoring the application settings before
restarting. In the current background session, its output is in
`/tmp/manual-dashboard-slider.log`; foreground sessions print directly in
their terminal. Stop an existing preview too if it owns port 8765:

```bash
docker stop ros2-manual-preview
```

From a stopped setup, run this on the **Jetson host**, not inside a container:

```bash
bash /home/Waterway/ros2_ws/tools/start_manual_dashboard.sh \
  --hardware --max-erpm 20000 --max-reverse-erpm 20000
```

Leave this terminal open. The helper starts the required containers, the
VESC USB driver, motor/steering guards, manual adapter and Foxglove bridge.
It verifies the controller, backs up application settings and temporarily
enables servo output. No separate bridge or container launch is needed for
manual driving. The session uses ROS domain 0 and starts disabled, with a
shared selected limit of **250 ERPM** and ceilings of **20,000 ERPM** in both
directions. These are electrical RPM limits, not calibrated vehicle speed.
The requested ceiling is not a verified ground-driving speed; gearing and
wheel diameter remain to be checked before speed calibration.

### 3. Open Foxglove on Windows

The working extension is **waterway.erpm-limit 0.2.0**. Installation is needed
once per Windows computer; reuse the saved layout for later sessions. If
needed, download the full layout/extension bundle in Windows PowerShell:

```powershell
scp Waterway@100.98.124.67:/home/Waterway/ros2_ws/dashboards/manual-dashboard-slider.zip "$env:USERPROFILE\Downloads\manual-dashboard-slider.zip"
```

Extract the ZIP, drag `waterway.erpm-limit-0.2.0.foxe` onto Foxglove to install,
then choose **Layouts → Import from file… → manual-controls.json**. To keep
your own layout, add **Motor ERPM Limit** and **Keyboard Drive** panels instead.
Save your layout after arranging the panels.

Connect with **Foxglove WebSocket** to `ws://100.98.124.67:8765`. The helper
prints the current connection address if it changes. Check `/manual/status`
for `mode: hardware` and `drive.controller_ready: true`.

1. Set **Motor ERPM Limit** to a low value for the first check. Read the
   **Applied** values to confirm it. Release throttle before changing it.
2. Click **ENABLE MANUAL**, then click inside **Keyboard Drive**.
3. Hold **Space** while using **W/↑** forward, **S/↓** reverse, **A/←** left,
   or **D/→** right. Drive and steering keys can be combined.
4. Release **Space** to release drive and centre steering. Changing windows
   or leaving the keyboard panel also releases commands. Keep the keyboard
   panel focused while driving.
5. **Esc** or the red **STOP** button latches Stop. Click **RESET STOP**, then
   **ENABLE MANUAL** to resume. Reset alone does not enable drive.

Stationary/released controls disable after 15 seconds without input. A held
command missing for 0.3 seconds also disables controls; re-enable explicitly.
For the mouse Teleop pad, retain **Stop on release**, **10 Hz**, and up/down
values **+1/−1**. Stop releases motor current and allows coasting.

### 4. Optional camera and video — Jetson terminals 2 and 3

Connect the D435i first. The camera container needs `/dev/video0` through
`/dev/video5` to exist. Check on the Jetson:

```bash
ls -l /dev/video*
lsusb -t
```

In a **second Jetson host terminal**, start the camera. These commands run
the ROS launch inside the camera container, with domain 0 matching manual:

```bash
docker start ros2
docker exec -it -e ROS_DOMAIN_ID=0 ros2 bash -lc \
  'source /opt/ros/jazzy/setup.bash; source /ros2_ws/install/setup.bash; exec ros2 launch realsense2_camera rs_launch.py enable_color:=true enable_depth:=true align_depth.enable:=true rgb_camera.color_profile:=640,480,15 depth_module.depth_profile:=640,480,15'
```

Leave that terminal open. In a **third Jetson host terminal**, start the
compressed image previews:

```bash
docker exec -it -e ROS_DOMAIN_ID=0 ros2 bash -lc \
  'source /opt/ros/jazzy/setup.bash; source /ros2_ws/install/setup.bash; exec ros2 launch car_vision remote_dashboard.launch.py bridge:=false'
```

`bridge:=false` is essential for this combined setup: manual driving already
owns the Foxglove bridge. Select `/dashboard/color/h264` in the Image panel.
The optional depth preview is `/dashboard/depth/compressed`. The camera
stays independent of manual control and can be omitted from the session.

Optional distance/status subscriber, in another Jetson host terminal:

```bash
docker exec -it -e ROS_DOMAIN_ID=0 ros2 bash -lc \
  'source /opt/ros/jazzy/setup.bash; source /ros2_ws/install/setup.bash; exec ros2 run car_vision camera_test'
```

### 5. Finish the session

1. Release Space and click **DISABLE** in Foxglove.
2. If running video, press **Ctrl+C** in the preview and camera terminals.
3. Press **Ctrl+C** in the manual-driving terminal. Keep the VESC powered
   and USB connected until it prints **Servo output disabled; application
   settings restored exactly.** Then close the terminal or disconnect power.
4. If you want to stop the now-idle containers afterwards, run:

```bash
docker stop ros2-manual ros2 vesc-firmware-tools
```

For the current background manual session, use `docker stop ros2-manual`
instead of Ctrl+C, then wait for its host helper's restoration message in
`/tmp/manual-dashboard-slider.log`. Stop `vesc-firmware-tools` only after the
manual helper finishes; it needs that container for restoring settings.
Container restart or Jetson reboot requires running the startup helper again.

If startup reports **servo output already enabled** after an interrupted
shutdown, disable servo output in VESC Tool, write the application settings,
disconnect the Tool/bridge, and retry. Do not bypass the helper's checks.
The VESC Tool connection helper is:

```bash
bash /home/Waterway/ros2_ws/tools/vesc_setup_bridge.sh
```

It prints the Windows forwarding command. The Tool and manual ROS driver
must take turns using the serial connection.

## Other useful commands

**Which terminal am I in?**

- `Waterway@localhost:...$`: Jetson host terminal; use Docker and hardware commands.
- `root@localhost:...#`: ROS container; source ROS before running ROS commands.
- Run long-lived camera, bridge, and subscriber commands in separate terminals.
- Ctrl+C stops the foreground command. `exit` leaves a container shell without
  stopping other nodes. `docker stop ros2` stops all processes in that container.

**Jetson: container management**

```bash
# Show running containers
docker ps

# Show all containers, including stopped ones
docker ps -a

# Start the existing ROS container
docker start ros2

# Open a shell inside the running container
docker exec -it ros2 bash

# Stop everything in the ROS container
docker stop ros2

# Restart the container; manually launched nodes need to be started again
docker restart ros2

# Show USB-device mappings
docker inspect ros2 --format '{{json .HostConfig.Devices}}'

# Show workspace and USB bind mounts
docker inspect ros2 --format '{{json .Mounts}}'

# Confirm container network mode
docker inspect ros2 --format '{{.HostConfig.NetworkMode}}'

# Watch the container's CPU and memory use; Ctrl+C exits
docker stats ros2
```

The current container requires its mapped `/dev/video0` through `/dev/video5`
devices to exist when starting. Connect the D435i first. Container restart does
not automatically restart the camera or Foxglove.

**Jetson: hardware, networking, and system checks**

```bash
# Host workspace
cd /home/Waterway/ros2_ws

# See attached USB devices
lsusb

# See USB link speeds: 5000M is a 5 Gbps USB 3 connection
lsusb -t

# Camera device files
ls -l /dev/video*

# Stable serial-device names, useful for the VESC
ls -l /dev/serial/by-id/

# Serial-device files; missing devices produce a normal 'No such file' message
ls -l /dev/ttyACM* /dev/ttyUSB*

# RealSense SDK camera details
rs-enumerate-devices

# Network interfaces and IP addresses
ip -brief address
hostname -I

# Tailscale connection status
tailscale status

# RAM and disk space
free -h
df -h /home/Waterway/ros2_ws

# Running processes and CPU use; q exits
top

# Recent kernel messages, useful for USB problems
sudo journalctl -k --since '10 minutes ago' --no-pager
```

**Container: initialize every new shell**

```bash
source /opt/ros/jazzy/setup.bash
source /ros2_ws/install/setup.bash
cd /ros2_ws
```

**Container: camera and dashboard**

This section is for camera-only operation. For camera plus manual driving,
use the combined startup above and `bridge:=false` for the preview launch.

Start the camera in one terminal. This is the latest lower-bandwidth profile:

```bash
ros2 launch realsense2_camera rs_launch.py \
  enable_color:=true \
  enable_depth:=true \
  align_depth.enable:=true \
  rgb_camera.color_profile:=640,480,15 \
  depth_module.depth_profile:=640,480,15
```

For 30 FPS, change both profile arguments from `640,480,15` to `640,480,30`.
Stop the first camera launch before starting another.

In another initialized container terminal, start the compressed dashboard and
its bridge. This is the recommended mode over Tailscale:

```bash
ros2 launch car_vision remote_dashboard.launch.py
```

Foxglove on the computer connects to `ws://100.98.124.67:8765` over Tailscale,
or `ws://10.17.78.70:8765` on the Jetson's local network.
If an IP changes, use its current address instead. Select these Image topics:

- Color: `/dashboard/color/h264` (H.264, up to 15 FPS, 600 kbit/s target).
- Color fallback: `/dashboard/color/compressed` (JPEG, up to 10 FPS).
- Depth: `/dashboard/depth/compressed` (up to 5 FPS, colored depth preview).

Select one color preview for normal use; displaying both transmits both.
Close the previous raw-depth panel. The depth JPEG is for viewing; use
`/camera_test` for numeric center distance. The raw ROS image topics remain
available to your programs and recordings. Preview details are in
`src/car_vision/README.md`.

For slower connections, use:

```bash
ros2 launch car_vision remote_dashboard.launch.py \
  h264_fps:=10 h264_bitrate_kbps:=350 depth_fps:=3.0
```

For JPEG only, launch with `h264:=false`. Adjust JPEG with `color_fps:=5.0`
and `jpeg_quality:=50`. H.264 uses CPU encoding on the Orin Nano and sends
keyframes about once a second so new viewers can start decoding. It reduces
bandwidth but remote viewing delay still depends on the connection.
`/dashboard/h264/status` reports freshness, encoding time, and failure count.

For raw images on the local network, stop the remote dashboard launch first,
then start the original bridge. Only one bridge can use port 8765:

```bash
ros2 launch foxglove_bridge foxglove_bridge_launch.xml \
  max_qos_depth:=1 send_buffer_limit:=3000000 message_backlog_size:=64
```

In another initialized container terminal, run the distance/status subscriber:

```bash
ros2 run car_vision camera_test
```

**Container: inspect ROS**

```bash
# Nodes, topics, packages, services
ros2 node list
ros2 topic list
ros2 pkg list
ros2 service list

# Camera node connections
ros2 node info /camera/camera

# Publisher, subscriber, and QoS details
ros2 topic info /camera/camera/color/image_raw --verbose

# Measured color and aligned-depth arrival rates; Ctrl+C stops each check
ros2 topic hz /camera/camera/color/image_raw
ros2 topic hz /camera/camera/aligned_depth_to_color/image_raw

# Read the small status message rather than dumping image pixel arrays
ros2 topic echo /camera_test

# Camera parameters and configured profiles
ros2 param list /camera/camera
ros2 param get /camera/camera rgb_camera.color_profile
ros2 param get /camera/camera depth_module.depth_profile

# If the CLI shows a stale graph, restart its discovery daemon
ros2 daemon stop
ros2 daemon start
```

`ros2 topic hz` measures messages received by its own subscriber. Its rate can
be lower than the sensor rate under load; it is a diagnostic, not a guarantee.

**Container: build and test**

```bash
cd /ros2_ws
source /opt/ros/jazzy/setup.bash

# Build camera code
colcon build --packages-select car_vision

# Build the motor guard, VESC driver, and VESC message definitions
colcon build --packages-select vesc_msgs vesc_driver car_drive \
  --cmake-args -DBUILD_TESTING=OFF

# Reload the workspace after a successful build
source /ros2_ws/install/setup.bash

# Run the drive's software tests; no serial device is opened
python3 -m pytest /ros2_ws/src/car_drive/test -q

# Show installed executable names
ros2 pkg executables car_vision
ros2 pkg executables car_drive
ros2 pkg executables vesc_driver
```

**Container: motor preview only**

Use these examples with the preview launch below and no hardware drive launch
running. The limits and targets here are demonstration values, not tested motor
settings. Preview never starts the serial driver.

Terminal 1:

```bash
ros2 launch car_drive drive.launch.py preview:=true max_erpm:=1000.0
```

Terminal 2, initialized as above, starts a continuous simulated request:

```bash
ros2 topic pub --rate 10 /drive/command_erpm std_msgs/msg/Float64 '{data: 500.0}'
```

Terminal 3, initialized as above, confirms preview and enables it:

```bash
ros2 param get /drive_node preview
ros2 service call /drive/enable std_srvs/srv/SetBool '{data: true}'
```

Inspect or disable drive from another terminal:

```bash
ros2 topic echo /drive/status
ros2 topic echo /drive/target_erpm
ros2 service call /drive/enable std_srvs/srv/SetBool '{data: false}'
```

The publisher must run continuously; if it stops, the guard disables after
0.5 seconds. A new enable is then required.

Optional latched software stop and reset:

```bash
# Latch current release
ros2 topic pub --once /drive/stop std_msgs/msg/Bool '{data: true}'

# Clear the stop input, then clear the latch; this does not enable drive
ros2 topic pub --once /drive/stop std_msgs/msg/Bool '{data: false}'
ros2 service call /drive/reset_stop std_srvs/srv/Trigger '{}'
```

In hardware mode, disabled/stop output releases motor current and allows
coasting; it is not a physical emergency stop. The manual dashboard helper provides a serial-mapped container. Follow
`dashboards/README.md` before a hardware launch.

**Container: camera recordings**

```bash
# Record color, aligned depth, calibration, and status; Ctrl+C finishes recording
mkdir -p /ros2_ws/recordings
ros2 bag record -o /ros2_ws/recordings/camera_recording \
  /camera/camera/color/image_raw \
  /camera/camera/color/camera_info \
  /camera/camera/aligned_depth_to_color/image_raw \
  /camera/camera/aligned_depth_to_color/camera_info \
  /camera_test

# Inspect a recording
ros2 bag info /ros2_ws/recordings/camera_recording

# Replay a recording; first stop the live camera to avoid duplicate image sources
ros2 bag play /ros2_ws/recordings/camera_recording
```

Use a different output directory name for each recording. Raw image recordings
can become large. The recording directory also appears on the host at
`/home/Waterway/ros2_ws/recordings`.

**Jetson: logs from sessions started in the background by Codex**

While the container is running, these show the files from the previous background
launches. Foreground launches print their logs directly in their terminal.
These files may contain old output after restarting the container.

```bash
docker exec ros2 tail -n 50 /tmp/realsense-camera.log
docker exec ros2 tail -n 50 /tmp/camera-test.log
docker exec ros2 tail -n 50 /tmp/foxglove-bridge.log
docker exec ros2 tail -n 50 /tmp/remote-dashboard.log
```


**Jetson: Foxglove manual dashboard and steering**

```bash
# USB-free preview; leave this terminal open
bash /home/Waterway/ros2_ws/tools/start_manual_dashboard.sh --preview

# Stop the preview and its bridge from another terminal
docker stop ros2-manual-preview

# Explicit hardware session, steering enabled only on request, propulsion cap zero
bash /home/Waterway/ros2_ws/tools/start_manual_dashboard.sh --hardware

# Standalone steering preview on ROS domain 77 (no dashboard)
bash /home/Waterway/ros2_ws/tools/start_steering.sh --preview
```

Install extension 0.2.0 and use the saved Foxglove layout at
`ws://100.98.124.67:8765`. Click ENABLE MANUAL, focus Keyboard Drive and hold
Space with WASD/arrows. Release Space to release drive and centre steering.
STOP latches current release; RESET STOP leaves controls disabled. Preview
has no USB mapping. Hardware without explicit ERPM ceilings defaults to zero
propulsion. See the startup guide at the top for the current driving session.

The user-requested slider session allows up to 20,000 ERPM in both directions,
with a shared starting limit of 250 ERPM and drive disabled:

```bash
bash /home/Waterway/ros2_ws/tools/start_manual_dashboard.sh --hardware --max-erpm 20000 --max-reverse-erpm 20000
```

Stop the previous dashboard session before restarting with new ceilings. The
Windows slider and layout are packaged in `dashboards/manual-dashboard-slider.zip`;
installation steps are in `dashboards/INSTALL-WINDOWS.md`. Changing the slider
requires released throttle and never enables drive. The maximum was checked in
software only; it is not a calibrated ground speed.
