# Install the VESC Tool container on a new Jetson

This is the one-time setup needed by this repository's hardware-driving helpers.
It is separate from building the ROS dashboard image. Run the following commands
on the **Jetson host**, from the repository root, unless a step says otherwise.

The instructions build VESC Tool from unmodified upstream source for this
Jetson's ARM64 architecture. They do **not** update controller firmware, run
motor detection, enable drive, or change the controller's saved calibration.
Motor calibration stays on the VESC when moving the same car to a new Jetson.

## What the container is used for

`tools/start_steering.sh`, also called by the manual dashboard helper, uses
VESC Tool before and after a hardware session to export/check settings,
temporarily enable servo output, and restore/verify application settings.
During a driving session the ROS VESC driver communicates directly with the
controller; VESC Tool must not hold the serial port at the same time.

| Required item | Value used by the existing helpers |
| --- | --- |
| Container name | `vesc-firmware-tools` |
| Workspace mount | Repository root on host → `/work` in container |
| Controller mapping | Stable host USB path → `/dev/vesc` |
| Qt serial alias | `/dev/ttyACM0` → `/dev/vesc` inside container |
| Application path | `/work/build/vesc_tool_7_00/build/lin/vesc_tool_7.00` |
| Tool source revision | `6528c4e2a963e86ae4104737ddf7c76ffc987d84` (`release_7_00`) |

The old container name includes "firmware", but installing it does not flash
firmware. This guide builds the tool with bundled motor firmware excluded.

## 1. Prerequisites

- Jetson running a compatible Linux/JetPack installation, with Docker available.
- Docker commands work as your logged-in user. Reconnect the SSH session after
  changing Docker group membership, if needed.
- Clone this repository and restore its ROS dependencies as described in
  [the main README](../README.md#restore-a-checkout).
- For creating the hardware-mapped container, connect and power the same VESC.
  Keep drive wheels raised and steering clear during initial checks.
- Disconnect Windows VESC Tool and stop any USB/TCP bridge or ROS hardware
  session before checking serial access.

Check whether the tool container already exists:

```bash
docker ps -a --filter name=vesc-firmware-tools
```

If it exists and already works, do not recreate it. Verify its mount and
application path using step 5. An old container is not automatically updated
by rebuilding an image or pulling this repository. If a container has the wrong
mount/device, first stop any control session and allow its cleanup to finish;
retain the old container until its replacement has been verified.

## 2. Build the dependency image

From the repository root:

```bash
docker build -f docker/vesc-tool.Dockerfile \
  -t waterway/vesc-tool-runtime:7.00 docker
```

This installs the Qt 5 development and runtime packages needed by the upstream
project, along with the compiler and process-checking tools. It builds natively
for the Docker host architecture; do not use an x86 executable copied from a PC.
The image itself does not contain the VESC Tool application yet.

## 3. Fetch the exact tool source

The following block clones only when the destination is absent and refuses to
silently change an existing checkout at another revision. It does not reset any
existing source changes.

```bash
(
  set -eu
  mkdir -p build
  if [ ! -e build/vesc_tool_7_00 ]; then
    git clone --branch release_7_00 \
      https://github.com/vedderb/vesc_tool.git build/vesc_tool_7_00
    git -C build/vesc_tool_7_00 checkout --detach \
      6528c4e2a963e86ae4104737ddf7c76ffc987d84
  fi
  test "$(git -C build/vesc_tool_7_00 rev-parse HEAD)" = \
    6528c4e2a963e86ae4104737ddf7c76ffc987d84
  test -z "$(git -C build/vesc_tool_7_00 status --porcelain --untracked-files=no)"
  git -C build/vesc_tool_7_00 log -1 --oneline
)
```

`build/` is ignored by this repository. The fetched source and the executable
will remain local to the Jetson. Keep the upstream license with that source.

## 4. Create the container and compile the application

Find the stable USB device path on the host:

```bash
ls -l /dev/serial/by-id/
```

For the existing car the path is:

```text
/dev/serial/by-id/usb-STMicroelectronics_ChibiOS_RT_Virtual_COM_Port_304-if00
```

Check it exists, then create the container. This command expects no container
with the same name; Docker will refuse to replace one automatically.

```bash
test -e /dev/serial/by-id/usb-STMicroelectronics_ChibiOS_RT_Virtual_COM_Port_304-if00

docker create --name vesc-firmware-tools --init \
  --mount "type=bind,src=$PWD,dst=/work" \
  --device /dev/serial/by-id/usb-STMicroelectronics_ChibiOS_RT_Virtual_COM_Port_304-if00:/dev/vesc \
  waterway/vesc-tool-runtime:7.00

docker start vesc-firmware-tools
```

Keep the default Docker bridge network. The optional Windows VESC Tool tunnel
helper expects that network and uses SSH forwarding; no published Docker ports
or privileged container are needed.

Compile the pinned application with two workers to limit memory use:

```bash
docker exec vesc-firmware-tools git config --global --add \
  safe.directory /work/build/vesc_tool_7_00

docker exec -w /work/build/vesc_tool_7_00 vesc-firmware-tools \
  qmake -config release 'CONFIG += release_lin build_original exclude_fw'

docker exec -w /work/build/vesc_tool_7_00 vesc-firmware-tools make -j2
```

Let these commands finish successfully before continuing. Compilation can take
several minutes or longer depending on available CPU, memory and cooling. This
compiles VESC Tool; it does not compile or upload motor-controller firmware.

The Git setting trusts only this source path inside the container. It lets
qmake record the source revision when the checkout belongs to the host user
but the compiler runs as container root; it does not change host Git settings.

## 5. Verify installation without changing controller settings

Inspect the mount and mapped device:

```bash
docker inspect vesc-firmware-tools \
  --format 'Mounts={{json .Mounts}} Devices={{json .HostConfig.Devices}}'
```

Create the two aliases used by existing helpers, only if absent:

```bash
docker exec vesc-firmware-tools sh -eu -c '
  test -e /dev/vesc
  test -e /dev/ttyACM0 || ln -s /dev/vesc /dev/ttyACM0
  test -e /ros2_ws || ln -s /work /ros2_ws
  test -x /work/build/vesc_tool_7_00/build/lin/vesc_tool_7.00
'

docker exec vesc-firmware-tools \
  /work/build/vesc_tool_7_00/build/lin/vesc_tool_7.00 --offscreen --help
```

The help command tests executable startup and Qt dependencies. It does not
verify controller communication or send motion commands.

For an optional **read-only** communication check, with no ROS hardware driver
or Windows VESC Tool connected:

```bash
mkdir -p backups/vesc/install-check
docker exec vesc-firmware-tools \
  /work/build/vesc_tool_7_00/build/lin/vesc_tool_7.00 \
  --offscreen --vescPort /dev/ttyACM0 \
  --getAppConf /work/backups/vesc/install-check/app-readback.xml
```

This exports the application settings without writing them. Keep this local
export out of Git. A successful read is not proof of correct steering or motor
calibration; the existing hardware helper performs additional checks.

## 6. Continue with the ROS setup

Build the ROS drive packages separately using the dashboard image, as described
in [the README](../README.md#build-the-manual-control-environment). Then use
[the command reference](../COMMANDS.md#start-here-from-stopped-to-manual-driving)
for the manual dashboard and optional camera.

If the clone is in a different directory from `/home/Waterway/ros2_ws`, run the
helpers relative to the repository root, for example
`bash tools/start_manual_dashboard.sh --hardware`, rather than copying an old
absolute workspace path. The hardware default motor ceilings are zero; choose
the session limits deliberately using the documented flags.

The helpers still verify the specific controller's identity and saved steering
profile. A new Jetson on the same car can reuse them. A different VESC, motor or
steering assembly needs its own reviewed configuration; installing this tool
does not make another car calibrated.

If you later use `tools/vesc_setup_bridge.sh` to connect Windows VESC Tool,
its printed SSH example uses the original `Waterway` account. Substitute the
new Jetson's login name and reachable address when they differ.

Keep the tool container available until the hardware helper has finished its
exit cleanup. Stop the driving session first; do not stop `vesc-firmware-tools`
while the helper is trying to restore servo settings.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Docker socket permission denied | Confirm Docker works for the logged-in user; reconnect after group changes. |
| Container name already exists | Inspect/reuse the existing container; do not delete it while a control session is active. |
| USB path absent or device cannot be added | Power/connect the VESC and inspect `/dev/serial/by-id/` on the host. |
| Source revision/status check fails | Inspect the existing source; do not discard local changes to force the check through. |
| Git reports "dubious ownership" during qmake | Run the container-only `safe.directory` command from step 4. |
| qmake reports an unknown Qt module | Verify the container uses the dependency image from step 2. |
| Compiler is killed | Reduce to `make -j1` and check memory, disk space and cooling. |
| Linker errors after an interrupted compilation | In the tool source directory inside the container, run `make clean`, repeat qmake, then rebuild to discard partial object files. |
| Tool binary missing | Confirm qmake/make completed in `/work/build/vesc_tool_7_00`. |
| Qt attempts to use a display | Pass `--offscreen`; the supplied image also sets Qt's offscreen environment. |
| Serial device is busy | Disconnect VESC Tool/TCP bridge and stop the competing ROS driver. |
| Device disappears after reconnect | Confirm the host path; the existing Docker device mapping may need a stopped-container restart. |
| Helper reports identity/configuration mismatch | Review the actual controller and firmware; do not bypass the check merely to start driving. |

Upstream build instructions: [VESC Tool source at the pinned revision](https://github.com/vedderb/vesc_tool/tree/6528c4e2a963e86ae4104737ddf7c76ffc987d84).

## Verification record

On 2026-11-03, the dependency image was built on this ARM64 Jetson and the pinned
upstream source was compiled in an isolated test workspace. The resulting
`--offscreen --help` command exited successfully. The test container had no USB
devices mapped and no network access during compilation/startup. Shell examples
were syntax-checked and local documentation links checked. This verifies the
software build and CLI startup, not a fresh Jetson OS installation, USB
communication, physical motion or calibration on another vehicle.
