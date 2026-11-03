# Motor ERPM Limit and Keyboard Drive

Foxglove panel for the Jetson's guarded manual controls. One slider changes
the maximum electrical RPM for forward and reverse, up to the read-only
session ceilings and the requested 20,000 ERPM maximum.

The slider publishes only `/manual/erpm_limit` (`std_msgs/msg/Float64`), never motor,
steering or enable commands. The applied limit comes from `/manual/status`.
There is no automatic publishing on load, reconnect or a timer. The slider
locks while throttle is held or status is stale. Backend validation also
rejects moving-throttle changes, non-finite values and values outside the
session ceiling. Moving the slider does not renew the drive watchdog.

Copy the `.foxe` package to Windows, drag it onto Foxglove, then use **Add panel
→ Motor ERPM Limit** and/or **Add panel → Keyboard Drive**. A Foxglove developer
seat is required for local extensions:
https://docs.foxglove.dev/docs/extensions/local-development

This is plain CommonJS JavaScript with no runtime dependencies. Build the flat
ZIP `.foxe` using `python3 tools/package_erpm_slider.py` from the workspace root.
Run `node --test extensions/erpm-limit/test/*.test.cjs` to exercise the panel
against a mocked Foxglove context without ROS or hardware.

Keyboard Drive requires clicking its focus area and explicit manual enable.
Hold Space plus WASD or arrow keys; release Space to release drive and centre.
Escape publishes the shared latched Stop. Focus/window/visibility/status loss
clears held keys and attempts zero output, with the ROS watchdog as backup.
Publishing is at 10 Hz only for held nonzero input; idle does not keep manual
enabled indefinitely. The panel never publishes enable/reset or raw VESC
commands. It advertises the same Twist schema as Foxglove's native Teleop.
