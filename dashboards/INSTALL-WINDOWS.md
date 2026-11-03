# Install the ERPM slider and keyboard controls in Windows Foxglove

1. Extract `manual-dashboard-slider.zip` into a folder.
2. Drag `waterway.erpm-limit-0.2.0.foxe` onto the Foxglove window and install it.
   This updates the existing extension and adds **Keyboard Drive**. Close and
   reopen Foxglove after upgrading if the new panel is not listed.
3. Choose **Layouts → Import from file…**, then select `manual-controls.json`.
4. Connect to `ws://100.98.124.67:8765` using Foxglove WebSocket.
5. The **Motor ERPM Limit** slider controls both forward and reverse. The
   updated hardware session starts at 250 ERPM and permits a maximum 20,000.
   Read the **Applied** values beneath the slider to confirm ROS accepted it.
6. Click **ENABLE MANUAL**, then click inside **Keyboard Drive**. Hold
   **Space** while pressing **W/↑** for forward, **S/↓** for reverse,
   **A/←** for left or **D/→** for right. Driving and steering can be combined.
7. Release **Space** to release drive and centre steering. **Esc** latches
   Stop; use **RESET STOP**, then **ENABLE MANUAL** to resume. Leaving the
   panel, switching windows or losing fresh status also releases commands.
   Held keys do not resume automatically after focus or connection loss.
8. Release drive before adjusting the slider. Moving it does not enable drive.

To keep your existing layout, install the `.foxe`, then choose **Add panel →
Keyboard Drive**. The existing **Motor ERPM Limit** panel keeps working.
Keyboard controls are captured only inside the focused keyboard panel, so
typing elsewhere in Foxglove does not drive the car. If using the original
mouse arrow panel, retain **Stop on release**, **10 Hz**, and up/down +1/−1.

Local extensions require a Foxglove developer seat. If installation reports
a licensing restriction, retain the current layout and report that exact
message. See https://docs.foxglove.dev/docs/extensions/local-development.

These are motor electrical RPM limits, not calibrated vehicle speed. The
20,000 maximum is the requested ceiling; it was tested in software only.
The motor has four poles, so 20,000 ERPM corresponds to 10,000 motor RPM.
Gearing and wheel diameter still need verification before ground-speed
calibration. Continue the current test with all driven wheels raised.
