# Foxglove manual controls

For the complete daily startup/shutdown sequence, including optional camera
video, see [COMMANDS.md](../COMMANDS.md) or its plain-text copy `../COMMANDS.txt`.

`manual-controls.json` is an importable layout for the Windows Foxglove desktop
app. It uses native Publish, Teleop, Image and Raw Messages panels plus the
local **Motor ERPM Limit** and **Keyboard Drive** panels in
`waterway.erpm-limit-0.2.0.foxe`.

## Open on Windows

Copy the slider/layout bundle in Windows PowerShell:

```powershell
scp Waterway@100.98.124.67:/home/Waterway/ros2_ws/dashboards/manual-dashboard-slider.zip "$env:USERPROFILE\Downloads\manual-dashboard-slider.zip"
```

Extract the ZIP. Drag the `.foxe` onto Foxglove and install it, then choose
**Layouts → Import from file…** and select the extracted `manual-controls.json`.
Connect using **Foxglove WebSocket** at `ws://100.98.124.67:8765`.
See [Windows steps](INSTALL-WINDOWS.md). Local extensions require a developer
seat; [official installation guide](https://docs.foxglove.dev/docs/extensions/local-development).
[Official layout import instructions](https://docs.foxglove.dev/docs/visualization/layouts).
If using the mouse arrow panel, confirm **Stop on release** is enabled
and **Publish rate** is **10 Hz**, then save the layout. An earlier layout
used the wrong setting name (`stopOnRelease`); the corrected file uses
`autoSendStopOnRelease`. The user verified enabling the option resolved
disabling immediately after releasing an arrow.

## Preview

In a Jetson terminal:

```bash
bash /home/Waterway/ros2_ws/tools/start_manual_dashboard.sh --preview
```

Leave the terminal open. This starts a separate `ros2-manual-preview` container
with **no USB device mapping** and no VESC driver, on isolated ROS domain 83. Commands produce simulated
outputs only. Check `/manual/status`: `mode` must say `preview`.

1. Click **ENABLE MANUAL**. Status should show `enabled: true`.
2. Click inside **Keyboard Drive**, hold **Space**, and use **WASD** or arrow
   keys. W/↑ drives forward; S/↓ reverses; A/← steers left; D/→ steers right.
   Drive and steering keys can be combined. They use the selected ERPM limit
   and full measured steering range. Release Space to release drive and centre.
3. Esc latches Stop. Changing focus/window, hiding the page, closing the panel
   or losing fresh status releases input. Key repeat cannot resume controls
   after those events. Typing in other panels is not captured. The existing
   mouse Teleop panel remains usable in layouts where it is present.
4. **DISABLE** releases drive and centres steering. **STOP** also latches a
   stop. To resume after STOP, click **RESET STOP**, then **ENABLE MANUAL**.

The Teleop panel must retain **Stop on release: enabled** and publish at
**10 Hz**. Up requests the selected forward ERPM limit; down requests
the selected reverse limit. The common slider starts at 250 ERPM and can be
changed only with throttle released. Reverse is disabled unless the session explicitly
sets a reverse cap. The steering selection buttons use the full measured
range. A selection centres on release, disable, stop, input timeout or idle
timeout. Re-select steering for the next forward hold.

Held input missing for 0.3 s disables controls. Stationary selections and
released controls expire after 15 s without input. Reconnecting or sending a
late packet does not automatically enable controls. On a delayed connection,
timeouts can occur; they require an explicit new enable.

The image panel is reserved for `/dashboard/color/h264`; it stays blank until
the camera and compressed preview are running. The manual launch does not
start the camera.

Stop the preview with **Ctrl+C**, or from another Jetson terminal:

```bash
docker stop ros2-manual-preview
```

## Hardware sessions

The dashboard is not automatically switched to hardware. Disconnect Windows
VESC Tool and stop its TCP bridge first. End preview before starting hardware;
only one bridge can use port 8765.

For steering with propulsion limited to zero:

```bash
bash /home/Waterway/ros2_ws/tools/start_manual_dashboard.sh --hardware
```

This uses `ros2-manual`, with the stable VESC serial device mapped to `/dev/vesc`.
The helper verifies the controller identity, UART configuration and firmware
watchdog, backs up application settings, temporarily enables servo output,
and restores the application settings on normal session exit. It does not
change motor calibration or current limits. A hard power loss cannot run
cleanup. The firmware motor watchdog remains necessary, and the servo can
retain its last position if ROS/USB fails abruptly.

Hardware starts disabled. Enabling the zero-limit session permits steering
only. Keep the wheels lifted for initial checks. The saved steering profile
was physically checked unloaded at centre 0.5, left 0.0 and right 1.0. Servo
model remains a visual match to 2075X; the VESC's 5 V / 1 A accessory supply
has not been validated for loaded steering.

For intentional forward/reverse testing with all driven wheels raised:

```bash
bash /home/Waterway/ros2_ws/tools/start_manual_dashboard.sh --hardware --max-erpm 20000 --max-reverse-erpm 20000
```

The 20,000 ERPM session ceilings were explicitly requested by the user. They
are not calibrated vehicle speeds and have not been tested on the motor.
The common slider starts at 250 ERPM in each direction and allows selection
from 0 to 20,000 in steps of 50. ROS rejects changes while throttle is held,
and invalid or out-of-range input sets the limit to zero and disables manual
control. A limit change never enables drive or renews command freshness.
The backend clamps both directions to their independent read-only session
ceilings. With the equal ceilings above, both share the selected limit. For an
already-imported older layout, change **Up button → Value** to **1** and
**Down button → Value** to **−1**, keep **Stop button → linear x / 0**, and
save the layout. No re-import is required when changing those settings.
Hold an arrow to drive; release it to request zero current and centre steering.
Allow the wheels to stop before changing direction. The centre Teleop button
also sends zero; the red STOP button latches a stop requiring RESET STOP and
a new ENABLE MANUAL. **STOP releases motor current: the car can coast.** It
is not a physical emergency stop. Actual motor response at these low targets
remains to be observed by the user; Codex does not send nonzero hardware
commands while developing/testing the controls.
Gearing and wheel diameter remain to be checked before converting ERPM to
vehicle speed or adding speed-based driving.

## Camera on the same dashboard

With the existing camera container running, start the RealSense normally and
then run this in an initialized camera-container shell:

```bash
ros2 launch car_vision remote_dashboard.launch.py bridge:=false
```

This publishes compressed previews without starting a second bridge. Use the
same ROS domain as the manual dashboard (83 for preview, 0 for hardware).
Set `ROS_DOMAIN_ID=83` before launching camera nodes for preview, if needed. The camera container
requires its video devices to be present. It is not recreated by these helpers.

## Installation and verification

The helper builds `waterway/ros2-manual-dashboard:jazzy` if needed. Its Dockerfile
is `docker/manual-dashboard.Dockerfile`. The ROS 3.6.0 bridge package accepted
publishers outside `client_topic_whitelist` in an integration test. The image
therefore builds pinned official `ros-v3.6.0` source with a small check at the
shared client-publisher factory; the downloaded archive is SHA-256 verified.
Source and patch are retained in the image. The integration test attempts a
direct driver-topic advertisement and checks that it creates no ROS publisher.

Build the workspace in the preview container after changing source:

```bash
docker start ros2-manual-preview
docker exec -it ros2-manual-preview bash
source /opt/ros/jazzy/setup.bash
cd /ros2_ws
source install/setup.bash
colcon build --packages-select car_drive car_vision
source install/setup.bash
python3 -m pytest src/car_drive/test -q
```

Tests launch isolated previews on other ROS domains/ports and do not open USB.
They exercise enable, selected steering plus throttle, release, timeout,
stop/reset, bounds and bridge restrictions. Native panel rendering/import
still needs confirmation on Windows.

## ROS interface

`/manual/teleop` carries `geometry_msgs/msg/Twist` with **normalized input**:
`linear.x` is throttle and `angular.z` is steering (+left). It is deliberately
separate from `/cmd_vel`; values are not metres/second or radians/second.
All other axes must be zero. `/manual/steering_target` accepts a normalized
`std_msgs/msg/Float64` stationary selection. The adapter forwards requests
through the existing motor and steering guards.

`/manual/erpm_limit` accepts a Float64 common limit, bounded by the launch's
read-only forward/reverse ceilings. `/manual/status` reports `erpm_limit`,
`effective_forward_erpm`, `effective_reverse_erpm` and normalized `throttle`.
The slider panel publishes only this setting topic. The Keyboard Drive panel
publishes normalized `/manual/teleop` requests at 10 Hz only while focused,
manual-enabled, with fresh status, Space held and direction keys pressed.
It publishes zero on release/focus loss and Bool true on `/drive/stop` for Esc.
It never enables or resets the robot. Both panels load without publishing
commands and clear held keys after losing status or focus.
Source is in `extensions/erpm-limit`; rebuild the `.foxe` and Windows bundle
with `python3 tools/package_erpm_slider.py`. Panel tests run using Node's
built-in test runner and a mocked Foxglove context, without ROS or hardware.

Enable/disable and reset buttons publish Bool requests to
`/manual/enable_request` and `/manual/reset_stop_request`. Matching services
are `/manual/enable` (SetBool) and `/manual/reset_stop` (Trigger). `/manual/status`
contains JSON including the mode, limits, latest button result and guard states.
The bridge allows only these controls and `/drive/stop`; direct driver inputs
and guard-enable services are excluded. Other trusted ROS publishers on the
same domain can still bypass dashboard restrictions.

The bridge binds to the Jetson Tailscale address by default. Overrides are
`MANUAL_DASHBOARD_ADDRESS`, `MANUAL_DASHBOARD_PORT` and `MANUAL_DASHBOARD_DOMAIN`.
