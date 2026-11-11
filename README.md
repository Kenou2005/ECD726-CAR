# ECD726 RC car ROS workspace

ROS 2 Jazzy workspace for an indoor autonomous RC-car project, running on an
NVIDIA Jetson Orin Nano with ROS inside Docker.

## Current implementation

- `car_drive`: guarded VESC motor and servo control, manual command handling,
  telemetry checks, command timeouts and stop/reset handling.
- `car_vision`: RealSense colour/depth subscriptions and JPEG/H.264 previews.
- `car_lidar`: Hokuyo UST-10LX Ethernet launch, sensor-only Docker image and
  read-only scan viewing; live scans verified on 2026-11-10. Mounting transforms
  and obstacle coverage remain to be checked.
- Foxglove: Windows manual-driving dashboard, keyboard controls and a shared
  forward/reverse ERPM-limit slider.
- Docker: reproducible manual-dashboard image with a restricted Foxglove bridge.

Nav2 navigation, localization, MPPI control and autonomous
obstacle avoidance are **proposed work**, not implemented capabilities of this
repository. The team's YOLO artwork-perception component is a separate interface.

## Repository layout

| Path | Contents |
| --- | --- |
| `src/car_drive/` | Motor, steering and manual-control nodes and tests |
| `src/car_vision/` | Camera subscriptions and dashboard previews |
| `src/car_lidar/` | UST-10LX driver launch and scan-viewing configuration |
| `dependencies.repos` | Pinned upstream F1TENTH VESC driver revision |
| `docker/` | Dashboard image, VESC Tool dependency image and Foxglove bridge source patch |
| `docs/VESC_TOOL_SETUP.md` | One-time VESC Tool installation for a new Jetson |
| `docs/LIDAR_SETUP.md` | LiDAR switch/network connection, startup and Foxglove scans |
| `extensions/erpm-limit/` | Foxglove slider and keyboard-panel source |
| `dashboards/` | Dashboard layout, installation instructions and verification notes |
| `tools/` | Startup helpers, dependency restoration and extension packaging |
| `COMMANDS.md`, `COMMANDS.txt` | Jetson/container command reference |

Build outputs (`build`, `install`, `log`), controller backups, local firmware,
recordings, presentation media and generated extension packages stay outside Git.
Existing files in those directories are not deleted.

## Restore a checkout

On a Linux machine with Git and Python 3:

```bash
git clone https://github.com/Kenou2005/ECD726-CAR.git
cd ECD726-CAR
python3 tools/fetch_dependencies.py
```

The dependency manifest uses JSON syntax, which is valid YAML for `vcstool`.
The helper restores the pinned driver and creates the two `COLCON_IGNORE` files
used by this project. It refuses to switch or reset an existing driver checkout
at a different revision. The upstream repository retains its own license.

## Build the manual-control environment

From the repository root on a Docker-capable Linux host:

```bash
docker build -f docker/manual-dashboard.Dockerfile \
  -t waterway/ros2-manual-dashboard:jazzy docker
```

Build the drive packages using the same image, with no USB device mappings:

```bash
docker run --rm \
  --mount "type=bind,src=$PWD,dst=/ros2_ws" \
  waterway/ros2-manual-dashboard:jazzy bash -lc \
  'source /opt/ros/jazzy/setup.bash && cd /ros2_ws && colcon build --packages-select vesc_msgs vesc_driver car_drive --cmake-args -DBUILD_TESTING=OFF'
```

The camera package has additional ROS, OpenCV and GStreamer dependencies. See
[its setup instructions](src/car_vision/README.md) before building it.
ROS build outputs are specific to the machine and must be regenerated after
cloning rather than copied from another checkout.

## Preview the manual dashboard

```bash
MANUAL_DASHBOARD_ADDRESS=127.0.0.1 \
  bash tools/start_manual_dashboard.sh --preview
```

This uses simulated outputs without mapping the VESC into the container.
For a dashboard on another computer, choose an address reachable from that
computer, such as the Jetson's Tailscale address. By default the helper queries
Tailscale automatically.

Generate the Windows Foxglove installation bundle from tracked source:

```bash
python3 tools/package_erpm_slider.py
```

Then follow [the Windows installation guide](dashboards/INSTALL-WINDOWS.md).
Generated `.foxe` and `.zip` files are intentionally ignored by Git.

## Hardware-specific setup

For the Hokuyo UST-10LX, follow [LiDAR setup](docs/LIDAR_SETUP.md). You can prepare
its image before connecting the sensor with `bash tools/start_lidar.sh --build-only`.
An Ethernet switch is supported; the LiDAR needs separate power and an address
reachable from the Jetson. Its helper never changes host network settings.

The existing hardware helpers target the configured TRAMPA VESC 6 MkVI running
firmware 7.00. They check its USB identity and rely on the locally built VESC Tool
inside the `vesc-firmware-tools` container.

**On a new Jetson, follow [Install the VESC Tool container](docs/VESC_TOOL_SETUP.md)**
before a hardware-driving session. The guide covers the dependency image,
pinned source build, workspace/USB mappings, headless startup and an optional
read-only controller check. These are separate installation steps; cloning
the repository or building the dashboard image does not perform them automatically.
Installing the tool does not flash firmware or repeat motor calibration.

See [the drive documentation](src/car_drive/README.md) and
[the command reference](COMMANDS.md) for the current Jetson setup. Recorded paths,
network addresses, device identity and steering endpoints in those files belong
to this car; they are not universal defaults for another vehicle.

Steering positions have been checked on this car, but physical steering-angle,
gearing and vehicle-speed calibration remain pending. Current STOP behaviour
releases motor current and permits coasting; it is not active braking.

## Software checks without connected hardware

With Python 3 and pytest installed:

```bash
PYTHONPATH=src/car_drive python3 -m pytest -q \
  src/car_drive/test/test_guard.py \
  src/car_drive/test/test_steering_guard.py \
  src/car_drive/test/test_manual_input.py
```

With Node.js installed:

```bash
node --test extensions/erpm-limit/test/panel.test.cjs
```

ROS integration and video tests additionally require the corresponding ROS
environment; their package documentation describes those dependencies.

## Licensing

Keep upstream dependency licenses intact. `car_drive` and the Foxglove extension
declare Apache-2.0; `car_vision` still has a placeholder license declaration.
`car_lidar` declares Apache-2.0; the packaged upstream `urg_node` retains its BSD
license. No repository-wide license has been assigned by this import.
