# Hokuyo UST-10LX setup

The repository provides the `car_lidar` launch package and a separate Docker
image using the official Jazzy `urg_node` driver. **Live Ethernet scans and
Foxglove delivery were verified on 2026-11-10.** Mounting geometry, obstacle
coverage and extended operation still need validation.
This setup starts only the sensor and, optionally, a read-only Foxglove bridge.
It does not start motor/steering nodes, configure the Jetson network, or enable
autonomous driving.

## Hardware and Ethernet

A normal Ethernet switch is suitable. Connect the Jetson and LiDAR to the same
switch/VLAN. The switch can also remain connected to the existing network;
the LiDAR does not need internet access. Keep its separate power supply attached:
ordinary Ethernet, including a PoE switch on its own, does not supply its power.

Hokuyo specifies 12/24 V DC, an operating range of 10–30 V and 450 mA required
during startup. Use the manufacturer's wiring diagram for the exact unit and
an appropriate regulated supply. This car's 3S battery can fall below 10 V
near its configured discharge cutoff, so direct battery power is not assured
throughout a session. See [Hokuyo's specifications](https://www.hokuyo-aut.jp/search/single.php?serial=167).

The factory network settings are **192.168.0.10, TCP port 10940**. A previously
configured unit may have a different address. At the 2026-11-10 live test, the
Jetson's main Ethernet address was **192.168.1.190/24** on **enP8p1s0**. This
address is assigned by the network and can change; inspect it each time.
Plugging both devices into a switch or a router's LAN ports does not
automatically put their addresses in the same IP subnet.

When the unit is connected, first inspect the host without changing anything:

```bash
ip -brief address
ip route
ip route get 192.168.0.10
```

Two options are a separate USB-to-Ethernet adapter on the LiDAR subnet, or an
additional address on the existing Ethernet interface. For the latter, **only
after confirming that 192.168.0.20 is unused on that switch**, this temporary
example adds an address while retaining the existing address and default route:

```bash
# Jetson host; adapt interface/address to the actual network.
sudo ip address add 192.168.0.20/24 dev enP8p1s0
ping -c 3 192.168.0.10
ip route get 192.168.0.10
```

Do not replace the main address or default gateway while SSH depends on it.
The temporary address is lost after reboot or network reconfiguration; a
persistent NetworkManager configuration can be added after verifying the setup.
To undo only the address added by that example:

```bash
sudo ip address del 192.168.0.20/24 dev enP8p1s0
```

Tailscale connects the Windows dashboard to the Jetson. The LiDAR itself remains
on its local Ethernet connection; it does not need Tailscale installed.

## Build now, without the sensor

From the repository root on the Jetson:

```bash
bash tools/start_lidar.sh --build-only
```

This builds `waterway/ros2-lidar:jazzy`, including `car_lidar` in an internal
`/opt/car_lidar_ws` workspace. It reuses the project's patched bridge image,
building that base if necessary. It does not touch the host workspace's build
outputs or start any ROS processes. Docker caches unchanged build layers.

## Start once the LiDAR is connected and reachable

On the Jetson host, from the repository root:

```bash
bash tools/start_lidar.sh
# If this unit has a different address:
bash tools/start_lidar.sh --ip 192.168.0.10
```

Leave that terminal open. It starts an ephemeral `ros2-lidar` container with
host networking, ROS domain 0, no USB devices, and no workspace mount. The
driver connects by Ethernet. `Ctrl+C` stops the session and removes the
container; from another terminal use:

```bash
docker stop ros2-lidar
```

The bridge binds to the Jetson's Tailscale IPv4 address when available, otherwise
127.0.0.1. The helper prints the exact connection URL. For the existing LAN
address instead, or a different port:

```bash
bash tools/start_lidar.sh --address 192.168.1.190 --bridge-port 8765
```

Only one bridge can listen on a given address/port. For scans alongside an
existing manual dashboard, use its ROS domain and omit the second bridge:

```bash
# Current hardware manual dashboard uses domain 0.
bash tools/start_lidar.sh --no-viewer --domain 0
# A USB-free manual preview uses domain 83 instead.
# bash tools/start_lidar.sh --no-viewer --domain 83
```

The updated manual launch allows reading `/scan`, `/lidar/status` and
`/diagnostics`; its command-publishing permissions remain unchanged. Rebuild
`car_drive` in the manual image and restart that dashboard once to pick up the
updated launch file if its installed copy predates this change:

```bash
docker run --rm --mount "type=bind,src=$PWD,dst=/ros2_ws" \
  waterway/ros2-manual-dashboard:jazzy bash -lc \
  'source /opt/ros/jazzy/setup.bash && cd /ros2_ws && colcon build --packages-select car_drive'
```

## Foxglove display and diagnostics

In Windows Foxglove, use **Foxglove WebSocket** with the printed URL, e.g.
`ws://100.98.124.67:8765`:

1. Add a **3D** panel and open its settings.
2. Under **Topics**, enable **/scan first** so the panel receives scan messages.
3. Then open **Frame** and select **laser** as the fixed and display frame.
4. Save the dashboard layout in Windows Foxglove.

If the frame list is empty, check that `/scan` is enabled in this panel before
reopening the frame selector. This ordering resolved the empty frame list during
the live hardware check. Scan points should form the surrounding walls and any
objects crossing the scan plane.

For a clearer view of the 2D scan, try these display settings:

| Setting | Suggested value |
| --- | --- |
| View | Toggle the panel's 3D view off for a top-down 2D view |
| `/scan` point shape and size | Circle, 3–4 pixels |
| `/scan` colour | Flat, bright cyan or green; opacity 1 |
| `/scan` decay time | 0 for the current live scan |
| Grid | Size 10, divisions 10, dark grey `#404040`, draw behind on |
| Transform labels | Off to hide the large `laser` label |

Alternatively, use the Turbo colour map with `range` as the colour field and
fixed limits of 0–10 metres for a consistent distance colour scale. This changes
the display colours, not the sensor's measurement range. These are suggested
display settings; save the layout in Foxglove to retain them. See the
[Foxglove 3D panel documentation](https://docs.foxglove.dev/docs/visualization/panels/3d).

The standalone bridge is read-only: it offers no client publishing or service
calls. It can display scans without the motor battery/VESC connection when the
LiDAR and Jetson have their own suitable power sources.

From another Jetson terminal while the sensor container is running:

```bash
docker exec -it ros2-lidar bash
source /opt/ros/jazzy/setup.bash
source /opt/car_lidar_ws/install/setup.bash
ros2 topic info /scan --verbose
ros2 topic hz /scan
ros2 topic echo /scan --once --field header
ros2 topic echo /diagnostics
```

`/scan` uses `sensor_msgs/msg/LaserScan`, frame `laser`, distances in metres
and angles in radians. The baseline requests the full 270° field of view,
no clustering and no skipped scans, for a nominal **40 Hz** sensor rate.
Check the actual rate and ranges when hardware is available; CLI measurement
and remote viewing can be affected by load and networking.

Detailed status polling is disabled in the baseline; `/lidar/status` is reserved
for the driver's optional `laser_status` messages and may remain silent.
The driver publishes ordinary diagnostics independently. Driver parameters are
in `src/car_lidar/config/ust10lx.yaml`; changing them requires rebuilding the
image, which the helper does automatically using Docker's cache.

There is deliberately no assumed `base_link` → `laser` transform. Before
mapping/Nav2, measure the LiDAR's mounting position and orientation and add it
to the robot's TF/URDF description. Mount it so the scan plane intersects real
cones as well as walls; a horizontal 2D scan cannot see obstacles entirely below
or above that plane. Vehicle geometry, odometry and navigation integration
remain separate work.

## Software checks without hardware

The tests use an isolated ROS domain, a loopback-only bridge on port 18766,
and synthetic scan messages. They check scan delivery, rejected launch inputs,
read-only dashboard permissions, and clean shutdown, without starting a sensor
driver or a drive node:

```bash
docker run --rm --network host waterway/ros2-lidar:jazzy bash -lc \
  'source /opt/ros/jazzy/setup.bash && source /opt/car_lidar_ws/install/setup.bash && python3 -m pytest -q /opt/car_lidar_ws/src/car_lidar/test'
```

Passing these synthetic tests does not verify physical connectivity, mounting,
timestamps, scan alignment or obstacle avoidance. Check those on the vehicle.

## First live hardware check — 2026-11-10

The powered UST-10LX, device ID `B2232591`, responded at `192.168.0.10:10940`.
Its read-only version query reported firmware `4.0.2-A` and SCIP 2.2. The Jetson
retained its existing address and gateway; temporary `192.168.0.20/24` was added
to `enP8p1s0` to reach the sensor through the router's LAN.

The running driver produced `/scan` in frame `laser`, with 1,081 samples from
−135° to +135°. A five-second subscriber check received 197 scans at 39.1 Hz;
the driver's diagnostics reported 39.94 Hz against its 40 Hz target, streaming
status and zero scan-retrieval errors. Real scans also reached the read-only
Foxglove WebSocket at `ws://100.98.124.67:8765`.

The driver diagnostic fields for firmware version/date contained `receive error.`
despite the separate version query succeeding. This metadata-query issue has
not been diagnosed; scan streaming worked during this short check. This was
not an endurance test or a verification of mounting, range accuracy, time
synchronization, obstacle coverage or navigation.

The temporary address must be added again after reboot/network reconfiguration,
or made persistent once the final network arrangement is chosen. Stopping the
LiDAR container does not remove that host address. The startup helper itself
does not configure it; follow the network instructions above when needed.

Driver source and Jazzy support: [ros-drivers/urg_node, jazzy branch](https://github.com/ros-drivers/urg_node/tree/jazzy).
