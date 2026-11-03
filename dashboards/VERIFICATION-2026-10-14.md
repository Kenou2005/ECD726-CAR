# Manual dashboard verification — 2026-10-14

- Built `car_drive` and `car_vision` in Jazzy on the Jetson.
- Final drive test suite: **62 passed in 22.72 s**. Includes real official
  Foxglove WebSocket transport with zero and 1000 ERPM preview caps, input
  schema discovery for native panels, selected steering plus throttle,
  release/centre, stale-input disable, stop/reset and enable/disable.
- A direct `/drive/vesc/commands/motor/speed` client advertisement created a
  publisher with the installed unpatched bridge 3.6.0, despite the allowlist.
  The pinned-source image's factory check rejects it; the test verifies no
  bypass publisher exists in the ROS graph.
- Image: `waterway/ros2-manual-dashboard:jazzy`,
  `sha256:23c34b35f420f54809cae18c04e61a6b39406bce6610b66f20e8c28c18026349`.
  Official bridge source: `ros-v3.6.0`, commit
  `115b582496834d07e6ac6e8acf5676a883c6aec6`. Patch is retained in
  `docker/prepare-restricted-bridge.py`; archive and SDK have checksum checks.
- Preview helper startup and Ctrl+C shutdown checked; all four child nodes
  exited cleanly. Both shell helpers passed syntax checks. Layout JSON parsed.
- Final preview started at `ws://100.98.124.67:8765`, ROS domain 83.
  A read-only WebSocket subscription confirmed manual/drive/steering mode
  `preview`, disabled state, zero target and saved centre/left/right .5/0/1.
  Container is unprivileged with `Devices=[]` and only the workspace bind.
- `vesc-firmware-tools` was stopped after development; original `ros2` remains
  stopped. No VESC driver or camera was started for dashboard development.
  No hardware propulsion commands were sent. Earlier steering trials are
  separately recorded in `backups/vesc/2026-10-14-ros-steering-full-trial/`.
- Windows app rendering/import and physical driving through this dashboard
  still require user validation. Camera panel will be blank until camera
  previews are started. Setup is in `dashboards/README.md`.

Session logs: `/tmp/manual-dashboard-tests.log` and
`/tmp/manual-dashboard-preview.log` on the Jetson (temporary files).

## Subsequent hardware connection

The user reported the car did not move and confirmed all driven wheels were
raised and clear. Preview was stopped and `ros2-manual` started using
`start_manual_dashboard.sh --hardware --max-erpm 1000`, reverse disabled.
Application backup is `backups/vesc/steering-session-2026-10-14-174519/`.
The session temporarily enables servo output; its host helper remains running
to restore application settings when the hardware session ends.

Read-only checks through USB and the live Foxglove bridge confirmed firmware
7.00 / `60_MK6`, 11.5 V, zero current, zero ERPM and fault code 0. Dashboard
status reported `hardware`, disabled, and `controller_ready: true`.
No nonzero drive command was sent by Codex; physical response to the user's
dashboard input remains to be observed. The same connection URL is used.

A recently closed WebSocket left port 8765 in TIME_WAIT and the helper's initial
bind preflight rejected startup. Setting SO_REUSEADDR on that temporary socket
allowed restart; an explicit check confirmed a live listener still prevents
another launch. Hardware startup then succeeded. Log:
`/tmp/manual-dashboard-hardware.log` on the Jetson.

## Release setting and forward/reverse controls

The user observed automatic disabling after releasing an arrow. A passive
ROS capture confirmed held input stopped without a zero release message,
followed by `input_timeout`; telemetry was fault-free. The user found
**Stop on release** disabled in Foxglove and confirmed enabling it worked.
The current official Teleop frontend uses `autoSendStopOnRelease`, not the
original layout's `stopOnRelease` key. The layout now uses the correct key,
10 Hz publishing, up value +1 and down value −1. Captures after the UI change
contained zero-valued release messages. The watchdog was not relaxed.

At the user's request for drive controls, the hardware session was stopped;
its helper restored the application configuration exactly with servo output
disabled. Five fresh read-only USB samples showed 11.5 V, zero current,
zero ERPM and no fault. Software tests were expanded to cover reverse caps,
reverse release and actual WebSocket reverse commands on a USB-free preview:
**64 passed in 30.93 s**. No nonzero hardware command was sent by Codex.

Hardware was then restarted with forward cap 1000 ERPM and reverse cap 500
ERPM, starting disabled. A read-only WebSocket check confirmed both caps,
hardware mode, controller ready and no controller fault. Log:
`/tmp/manual-dashboard-drive.log`. The user can update the existing arrow
panel's up/down values to +1/−1, or import the corrected layout. Motor response
to these targets remains a physical observation for the user.

## Shared slider and requested 20,000 ERPM ceiling

The user requested a common forward/reverse limit slider and then explicitly
raised its maximum to 20,000 ERPM. Added a dependency-free local Foxglove panel
in `extensions/erpm-limit` and the guarded `/manual/erpm_limit` Float64 setting.
Slider changes require released throttle; invalid/out-of-range settings zero
the common limit and disable controls. Changes neither enable drive nor renew
command freshness. Status reports the common and effective directional limits.

Final verification: **72 ROS checks passed in 34.54 s**, including real bridge
tests of ±20,000 ERPM in USB-free preview, lower common caps, moving-throttle
change rejection and existing stop/watchdog/bridge restrictions. **5 panel
checks passed** against a mocked Foxglove context, covering no publishing on
initialization/render/reconnect, limit-only publication, bounds, acknowledgement,
throttle/status locks and cleanup. An earlier test harness wrote verbose launch
logs into an undrained pipe and stalled shutdown; redirecting those logs to a
temporary file resolved that harness issue. No watchdog timeout was relaxed.

The previous hardware session restored its application settings exactly. Five
fresh read-only samples before restart showed 11.5 V, zero current/ERPM and no
fault. Hardware then restarted with read-only ceilings ±20,000 ERPM and a
shared starting limit of 250 ERPM. Read-only WebSocket status confirmed those
values, hardware mode, disabled state, zero target and controller ready/no fault.
App backup: `backups/vesc/steering-session-2026-10-14-182601/`.
Live log: `/tmp/manual-dashboard-slider.log`.

Packaged the panel, corrected layout and Windows installation instructions in
`dashboards/manual-dashboard-slider.zip`; ZIP integrity and manifest/entrypoint
were checked. Bundle SHA-256:
`74bb64e59b841cbbc4c9ed42795fdf9bc53e0d1ad619ece68cd5272e81fdd7d9`.
Windows installation/rendering still requires the user's app. No nonzero
hardware motor command was sent by Codex, and 20,000 ERPM was not tested on
the physical motor. Gearing and vehicle-speed calibration remain deferred.

## Extension activation fix — version 0.1.1

The user saw `Unknown panel type: erpm-limit.Motor ERPM Limit`. The supplied
0.1.0 entrypoint used `exports.activate`, but Foxglove's loader supplies only
`module` and `require`. The earlier mocked context incorrectly supplied an
`exports` alias, masking the activation failure. Changed the entrypoint to
`module.exports.activate` and the test context to match the actual loader.

The original archived package now reproduces `exports is not defined` when
evaluated using Foxglove's `new Function('module','require',source)` mechanism.
The corrected 0.1.1 package registers `Motor ERPM Limit` using that same
mechanism. All 5 panel checks passed against the actual `.foxe`-extracted
entrypoint, with no global exports alias. No ROS/backend/hardware settings
were changed for this fix.

Fixed package: `dashboards/waterway.erpm-limit-0.1.1.foxe`, SHA-256
`e5b69145b5b9972492db6ff461e77cf8fac70d320c6541944d664c89baed6687`.
The Windows ZIP was rebuilt with 0.1.1; its updated SHA-256 is
`d9463e3728e915c72f1587a574aefbf8c7eb0d447edecd3659e2c2052c28c992`.
The broken package was moved to `backups/dashboard/` for the audit record.
The user must install the updated `.foxe` in Windows; existing layout IDs
remain valid. Actual Windows installation/rendering awaits user confirmation.

## Keyboard controls — version 0.2.0

The user asked how to obtain keyboard driving. The current native Teleop pad
has mouse handlers only. Added **Keyboard Drive** to the existing extension,
retaining **Motor ERPM Limit** and the corrected module-only activation format.
The prepared layout now places Keyboard Drive beneath the slider; existing
Windows layouts can simply add the new panel after installing the update.

Keyboard Drive requires focused panel, explicit manual enable, fresh status
and held Space. WASD/arrows publish normalized throttle and steering together
at 10 Hz using the same Twist schema as native Teleop. Space release, panel
blur, window blur, hidden document, stale status and unmount clear held input
and attempt zero. Key repeat cannot resume old held input. Escape latches the
shared Stop and locally blocks driving until a disabled-to-enabled backend
transition following reset. The panel never publishes enable/reset or raw
VESC commands. Keyboard events elsewhere in Foxglove are not captured.

All **10 panel checks passed against the actual 0.2.0 package entrypoint**,
including module-only activation, existing slider checks, focus/manual/Space
gating, simultaneous drive/steering, opposite-key cancellation, reverse,
release, focus/visibility/stale-status loss, repeat suppression, cleanup and
Escape reset/enable handling. Archive integrity/version were checked.
No ROS/backend/controller setting was changed and no physical motor command
was sent during development. Actual Windows keyboard operation remains a
user validation step. The hardware session continues to use its existing
20,000 ERPM ceilings and operator-selected shared limit.

## Daily command reference

The user confirmed keyboard controls worked and requested updated startup
instructions. Updated `COMMANDS.md` and generated `COMMANDS.txt` with the full
reference and a leading stopped-to-manual-driving sequence: Tailscale/SSH,
powered USB VESC, foreground manual helper, saved Foxglove panels, slider,
manual enable and focused Space/WASD control. Added optional domain-0 RealSense
and compressed previews with `bridge:=false`, plus orderly shutdown/settings
restoration and interrupted-shutdown recovery instructions.

The current manual session was left running; the camera was not started
because no `/dev/video*` devices were present. This was a documentation-only
update. No motor/servo commands or controller settings were changed.
