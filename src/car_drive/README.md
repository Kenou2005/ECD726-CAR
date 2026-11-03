# Motor and steering: VESC 6 MkVI over USB serial

`car_drive` adds guarded motor and steering control to the
[F1TENTH ROS 2 VESC driver](https://github.com/f1tenth/vesc/tree/ros2).
The driver source in `../vesc` is at
`153998df8545fe1781b975df88e411b4e71d4bfe` (version 1.1.0).
The controller runs official 7.00 / `60_MK6` firmware. ROS steering has been
physically checked unloaded; gearing and vehicle-speed calibration remain
pending. The manual dashboard defaults to a USB-free preview.

See [Foxglove manual controls](../../dashboards/README.md) for the Windows
layout, startup commands and controls. The preview helper is:

```bash
bash /home/Waterway/ros2_ws/tools/start_manual_dashboard.sh --preview
```

## Build in the existing ROS container

Dependencies installed during setup are `ros-jazzy-serial-driver`,
`ros-jazzy-asio-cmake-module`, `ros-jazzy-ament-cmake-auto`, and
`ros-jazzy-std-srvs`.
For a fresh container, install these before building.

```bash
docker start ros2
docker exec -it ros2 bash
source /opt/ros/jazzy/setup.bash
cd /ros2_ws
colcon build --packages-select vesc_msgs vesc_driver car_drive --cmake-args -DBUILD_TESTING=OFF
source install/setup.bash
```

The upstream repository also contains `vesc_ackermann` and the `vesc` meta
package; they remain excluded with `COLCON_IGNORE` files. Steering is handled
by `steering_node` without Ackermann speed/angle conversion.
The camera package is independent.

## Current firmware and motor setup

On 2026-10-09 the controller was updated to official stable firmware **7.00**
for **`60_MK6`**, matching the user's physical label: **TRAMPA VESC 6 MkVI**.
The previous firmware was 5.02 and reported `60_MK3`. The controller UUID
remained `2F0033000D47323135313837` across the update.

The official VESC Tool was built from `release_7_00` and used to upload its
built-in bootloader and the default firmware with hardware limits enabled.
Sources, checksums and update details are recorded in
`../../firmware/vesc/UPDATE-2026-10-09.md`.

Settings backups and final readbacks are in
`../../backups/vesc/2026-10-09-before-update/`. The previous operating limits,
direction and vehicle metadata were restored and read back. UART remains
115200 baud, controller ID 22, with a 1000 ms watchdog and zero timeout
braking. Final idle telemetry reported 11.6 V, zero current, zero estimated
ERPM and no fault. No motor movement command was sent during this update.

The user completed the motor wizard for the Traxxas 3351R Velineon 3500
on 2026-10-09. A subsequent read-only export confirms new saved sensorless
FOC calibration: resistance 6.33812 mΩ, inductance 2.63926 µH and flux linkage
0.000717798 Wb. Settings and telemetry are backed up in
`../../backups/vesc/2026-10-09-after-motor-setup/`.

The user confirmed smooth motor operation after detection. On 2026-10-14,
the user supplied the battery label ratings: 3S / 11.1 V nominal, 5000 mAh,
25C continuous discharge, 50C burst and 2C maximum charging. These correspond
to label-rated 125 A continuous discharge, 250 A burst (duration unspecified)
and 10 A maximum charge current. They do not establish wiring or motor limits.

Conservative initial battery settings were written with official VESC Tool
7.00 and read back: 60 A discharge, 5 A regen, with low-voltage reduction
starting at 10.2 V and ending at 9.6 V. Previous values were 99 A, 60 A regen,
and 9 V cutoff end. Only those three fields changed; all other motor fields
and the application configuration matched the immediate pre-write backup.
The user supplied motor ratings of 65 A continuous and 100 A peak on
2026-10-14 (peak duration unspecified). Motor drive and brake current limits
were reduced from ±72.5202 A to ±60 A. The absolute overcurrent fault threshold
was reduced from 108.78 A to 100 A; this is a fault threshold, not a commanded
100 A burst mode or a guarantee that transient current cannot overshoot.
Official Tool readback verified exactly these three changes, with all other
motor fields and all application fields preserved. Five post-write samples
reported 11.5 V, zero current, zero ERPM and no fault. No movement was commanded;
loaded thermal performance is still untested. Backups and the comparison are
in `../../backups/vesc/2026-10-14-motor-limits/`.

The user confirmed the motor marking says four poles on
2026-10-14. Pole-count metadata was corrected from 10 to 4 using official
VESC Tool and read back. Only `si_motor_poles` changed; all other motor fields
and application settings matched the immediate pre-write backup. Four poles
means two pole pairs: motor mechanical RPM = ERPM / 2. The user reports
checking physical direction and finding it correct on 2026-10-14. Gearing
verification is deferred at the user's request. Backup and verification are in
`../../backups/vesc/2026-10-14-four-poles/`; the readback reported idle and no
fault, and no motor movement command was sent.

Backups and complete comparisons are in
`../../backups/vesc/2026-10-14-battery-limits/`. Ten post-write samples reported
11.5 V, zero current, zero ERPM and no fault. No movement command was sent;
the temporary tools container was stopped after verification. This check
does not validate loaded operation or charging a fully charged battery by
regen. See the [official current-limit guidance](https://vesc-project.com/node/180).

The legacy `tools/vesc_motor_test.py` helper intentionally rejects firmware
7.00: its pulse was validated only on the former 5.02 configuration. Keep
that check in place until the motor setup and helper have been revalidated.
The ROS driver has been launched for steering with motor limits zero. No ROS
propulsion movement was commanded in those sessions. Preview and zero-limit
defaults remain in place. Sensorless ERPM alone does not verify physical motion.

### Steering bench status — 2026-10-14

The user verified straight-ahead at 0.5, left at 0.0 and right at 1.0. ROS
steering was tested with a slow six-second ramp along each leg of
centre → left → centre → right → centre, with motor limits zero. The user
confirmed full range was smooth, without binding or buzzing. The saved profile
is `config/steering_calibration.json`; positive normalized commands mean left.
Position commands are not physical angle feedback.

Readbacks in `../../backups/vesc/2026-10-14-ros-steering-full-trial/` show the
application configuration restored exactly with servo output disabled, motor
configuration unchanged and no reported controller fault. The hardware helper
also passed a startup/exit restoration check, saved under
`../../backups/vesc/steering-session-2026-10-14-170428/`.

The servo model remains a visual match to Traxxas 2075X. All three wires connect
directly to the VESC, without an external BEC. The 5 V / 1 A accessory supply
has not been validated under steering load.

For a steering-only preview, use:

```bash
bash /home/Waterway/ros2_ws/tools/start_steering.sh --preview
```

The explicit `--hardware` mode requires Windows VESC Tool and its TCP bridge
to be disconnected. It backs up settings, verifies UART/identity/watchdog,
temporarily enables servo output, launches guarded ROS steering with zero
propulsion limits, and disables servo output/restores application settings on
normal exit. It starts disabled. `/steering/enable` (SetBool) enables it;
`/steering/command` (Float64) accepts continuous normalized -1…1 input.
Before first enable it sends no servo command. Once controlled, disable,
software stop, invalid input, telemetry loss and command timeout request centre.
Hard process/USB/power failure cannot guarantee centring: the VESC servo output
has no equivalent of the motor firmware watchdog.

The standalone helper uses ROS domain 77 by default; use that domain in other
terminals. The manual dashboard coordinates both guards on domain 83 in preview or
domain 0 in hardware.
See [dashboard instructions](../../dashboards/README.md).

### Deferred gearing reminder

Direction: user checked and reports correct on 2026-10-14.
The user asked to leave gearing for now and be reminded later. Bring this
back up when resuming vehicle-speed calibration, odometry or speed-based
vehicle control. Verify total motor-to-wheel ratio (including internal
transmission/differentials), loaded wheel diameter and the ERPM-to-speed
conversion. Current gearing metadata is not physically verified; do not
present calculated vehicle speed as calibrated until this is checked.
No timed notification has been scheduled; this is a saved project checkpoint.

### Run the motor wizard from Windows through the Jetson

In the Jetson terminal, run:

```bash
bash /home/Waterway/ros2_ws/tools/vesc_setup_bridge.sh
```

Leave that terminal open. The helper prints an SSH forwarding command to run
in a separate **Windows PowerShell** window. Keep that window open as well.
In Windows VESC Tool 7.00, select **Connection → TCP Client**, address
`127.0.0.1`, port `65102`, then **Connect → Setup Motors FOC**.
[Download official VESC Tool](https://vesc-project.com/vesc_tool) if needed.

Starting the helper only connects the controller; motor detection starts
when requested in the wizard. Lift the driven wheels and keep the motor clear
before starting detection. Select the actual motor/battery specifications in
the wizard. After finishing and disconnecting VESC Tool, press Ctrl+C in both
terminals. The helper was verified using a read-only firmware query through
the bridge, including response CRC and the `7.00 / 60_MK6` identity.

The legacy pulse helper's automated checks do not touch hardware:

```bash
cd /home/Waterway/ros2_ws
python3 -m unittest discover -s tools -p 'test_vesc_motor_test.py' -v
```

## Preview today (no USB device required)

Preview publishes only under `/drive/preview`; it does not launch a serial
driver. `1000` below is an arbitrary preview limit, **not a tested motor limit**.
Leave `preview:=true` for these examples.

```bash
ros2 launch car_drive drive.launch.py preview:=true max_erpm:=1000.0
```

In a second container terminal, source the same ROS and workspace setup:

```bash
ros2 service call /drive/enable std_srvs/srv/SetBool '{data: true}'
ros2 topic pub --rate 10 /drive/command_erpm std_msgs/msg/Float64 '{data: 500.0}'
```

Stop the publisher with Ctrl+C. After 0.5 seconds the drive disables and
releases current. A new command stream cannot resume drive until explicitly
enabled again. To send the first command within the timeout, it is easiest
to start the publisher first, then call enable from another terminal.

```bash
ros2 service call /drive/enable std_srvs/srv/SetBool '{data: false}'
ros2 topic echo /drive/status
```

## Public interface and dashboard

| Interface | Type | Purpose |
| --- | --- | --- |
| `/drive/command_erpm` | `std_msgs/msg/Float64` | Requested motor electrical RPM; publish continuously |
| `/drive/enable` | `std_srvs/srv/SetBool` | Explicit enable/disable; startup is disabled |
| `/drive/stop` | `std_msgs/msg/Bool` | True latches a software current release |
| `/drive/reset_stop` | `std_srvs/srv/Trigger` | Clears latch only after stop input is false; remains disabled |
| `/drive/status` | `std_msgs/msg/String` | JSON status for Foxglove Raw Messages |
| `/drive/target_erpm` | `std_msgs/msg/Float64` | Effective target for Foxglove Plot or Gauge |
| `/drive/vesc/sensors/core` | `vesc_msgs/msg/VescStateStamped` | Hardware telemetry: voltage, current, electrical RPM, faults |

The existing Foxglove bridge will discover these topics while running.
Add Raw Messages for `/drive/status` and a Plot for `/drive/target_erpm.data`.
Once hardware is connected, plot telemetry fields such as `state.voltage_input`,
`state.current_motor`, and `state.speed`.

ERPM is electrical RPM, **not wheel RPM or metres/second**. We will add physical
speed conversion after determining motor pole pairs, gearing, and wheel size.
Reverse defaults to disabled. Zero input releases current instead of requesting
zero-speed PID braking.

## Motor hardware bring-up

1. First configure and verify the motor in VESC Tool, including battery/motor
   current limits and direction. Record the firmware version. USB communication
   alone does not establish that the motor power/configuration is ready.
2. Configure and verify the controller's own command timeout (for example
   0.5 seconds) and timeout brake current of zero for the initial coast test.
   Firmware must release the motor if ROS, Docker, USB, or Jetson power fails.
   The ROS watchdog alone cannot handle a crashed process.
3. Keep the driven wheels clear of the ground for the first bench test and
   have a physical power disconnect available. Software current release
   means **coasting**, not a guaranteed stop or a hardware emergency stop.
4. Connect USB and identify the stable serial name on the Jetson:

   ```bash
   ls -l /dev/serial/by-id/
   ls -l /dev/ttyACM* /dev/ttyUSB*
   ```

5. Expose that specific serial device to a ROS container. The current `ros2`
   container maps camera devices and USB bus files but **does not map a serial
   device**. A `/dev/bus/usb` bind is insufficient for the serial driver.
   Docker device mappings are chosen when a container is created. Preserve
   the existing container and its installed packages; do not delete it.
   The manual helper now creates `ros2-manual` with the identified serial mapping.
   Prefer a stable host `/dev/serial/by-id/...` path mapped to `/dev/vesc` inside
   the container, for example `--device=/dev/serial/by-id/<actual-id>:/dev/vesc`.
6. Start in hardware mode with **zero limits** for a telemetry-only session:

   ```bash
   ros2 launch car_drive drive.launch.py preview:=false port:=/dev/vesc
   ```

   This connects/polls telemetry and sends only zero-current release commands.
   Enable is rejected with zero limits. Verify telemetry and the firmware
   version before choosing a tested motor limit.
7. After those checks, stop the launch and restart with a tested `max_erpm`.
   Keep reverse at zero initially. Parameters are read-only during a run.
   Enable only for a deliberate bench test. These preview example RPM values
   must not be copied into a hardware run without checking the setup.

## Guard behavior and limitations

- Defaults: preview on; forward/reverse limits zero; command timeout 0.5 s;
  telemetry timeout 1.0 s. Zero limits refuse enable.
- Hardware enable requires recent, fault-free telemetry. Any controller fault,
  missing commands, invalid numeric command, or lost telemetry disables drive.
- Every enable discards previous commands. Fault/timeout recovery requires a
  new enable and a new command; it does not automatically resume motion.
- Command and telemetry watchdogs use monotonic time with a steady-clock timer,
  so paused simulation time does not pause them. Freshness measures arrival at
  this node, not the originating application's timestamp. Command publishers
  must stop publishing when their own input or perception is stale.
- Disabled/zero/timeout output is zero motor current, sent repeatedly. Shutdown
  release is best effort; the firmware watchdog is essential.
- Only guarded speed and zero-current topics are used. Other upstream command
  inputs are remapped away. ROS topics are **not access controls**: a publisher
  sending directly to the driver's inputs can bypass the guard. Restrict who
  can publish commands, including through the dashboard bridge.
- If a drive, steering, manual adapter or bridge process exits, its launch
  shuts down; no automatic respawn.
- No motor current limits are inferred from the VESC model; electrical limits
  remain configured in VESC Tool for the actual motor and battery.

## Verification

```bash
cd /ros2_ws
source /opt/ros/jazzy/setup.bash
source install/setup.bash
python3 -m pytest src/car_drive/test -q
```

Tests cover startup gating, motor/steering bounds, invalid input, timeout races,
telemetry faults, stop/reset and ROS services with simulated telemetry. A real
Foxglove bridge test checks manual buttons, selected steering plus throttle,
release, timeout, and direct-driver publication rejection. Tests do not open
a serial device or move a motor; Windows layout import remains a UI check.
