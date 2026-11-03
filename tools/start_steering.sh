#!/usr/bin/env bash
# Steering-only session: preview by default, explicit hardware mode, motor limits zero.
set -euo pipefail

mode=${1:---preview}
if [[ $# -gt 1 || ( "$mode" != --preview && "$mode" != --hardware ) ]]; then
    echo "Usage: bash $0 [--preview|--hardware]" >&2
    exit 2
fi
workspace=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
container=${STEERING_RUNTIME_CONTAINER:-vesc-firmware-tools}
tool_container=vesc-firmware-tools
device=/dev/serial/by-id/usb-STMicroelectronics_ChibiOS_RT_Virtual_COM_Port_304-if00
tool=/work/build/vesc_tool_7_00/build/lin/vesc_tool_7.00
profile="$workspace/src/car_drive/config/steering_calibration.json"
domain=${STEERING_ROS_DOMAIN_ID:-77}
dashboard=${STEERING_DASHBOARD:-false}
max_erpm=${STEERING_MAX_ERPM:-0.0}
max_reverse_erpm=${STEERING_MAX_REVERSE_ERPM:-0.0}

read -r center left right < <(python3 - "$workspace" "$profile" <<'PY'
import json,sys
sys.path.insert(0, sys.argv[1] + '/src/car_drive')
from car_drive.steering_guard import SteeringGuard
p = json.load(open(sys.argv[2]))
assert p['calibrated'] is True, 'Steering calibration has not been confirmed'
g = SteeringGuard(center=float(p['center']), left=float(p['left']),
                  right=float(p['right']), calibrated=True)
print(g.center, g.left, g.right)
PY
)

docker start "$container" >/dev/null
docker exec "$container" sh -c 'test -e /ros2_ws || ln -s /work /ros2_ws'
if docker exec "$container" pgrep -f \
    '/vesc_tool_7[.]00|/vesc_driver_node|/car_drive/(drive_node|steering_node)' >/dev/null; then
    echo 'A VESC Tool, drive or steering session is already running. Close it first.' >&2
    exit 1
fi

tool_command() {
    docker exec "$tool_container" "$tool" --offscreen --vescPort /dev/ttyACM0 "$@"
}

preview=true
if [[ "$mode" == --hardware ]]; then
    if [[ ! -e "$device" ]]; then
        echo 'VESC USB device is absent. Connect and power the controller.' >&2
        exit 1
    fi
    if fuser "$device" >/dev/null 2>&1; then
        echo 'VESC serial is in use. Disconnect VESC Tool and stop its bridge first.' >&2
        exit 1
    fi
    docker start "$tool_container" >/dev/null
    if docker exec "$tool_container" pgrep -f '/vesc_tool_7[.]00|/vesc_driver_node' >/dev/null; then
        echo 'VESC Tool or its serial bridge is still using the controller.' >&2
        exit 1
    fi
    docker exec "$tool_container" sh -c 'test -e /dev/ttyACM0 || ln -s /dev/vesc /dev/ttyACM0'
    session=$(TZ=America/New_York date +%Y-%m-%d-%H%M%S)
    backup="$workspace/backups/vesc/steering-session-$session"
    mkdir -p "$backup"
    in_backup="/work/backups/vesc/steering-session-$session"
    tool_command --getAppConf "$in_backup/app-before.xml"
    docker exec -i "$tool_container" python3 - "$in_backup" <<'PY'
import sys,xml.etree.ElementTree as E
from pathlib import Path
sys.path.insert(0, '/work/tools')
from vesc_motor_test import Vesc
p=Path(sys.argv[1])
a={x.tag:x.text for x in E.parse(p/'app-before.xml').getroot()}
assert a['app_to_use']=='3', 'Hardware session requires UART app, without PPM input'
assert a['servo_out_enable']=='0', 'Disable servo output in VESC Tool before starting'
assert 0<int(a['timeout_msec'])<=1000 and float(a['timeout_brake_current'])==0
v=Vesc('/dev/vesc')
try:
    fw=v.query(0,1); off=fw.index(0,3)+1
    assert fw[1:3]==bytes([7,0]) and fw[3:off-1]==b'60_MK6'
    assert fw[off:off+12].hex()=='2f0033000d47323135313837'
finally:
    v.close()
for name,value in [('enable.xml','1'),('disable.xml','0')]:
    r=E.Element('APPConfiguration')
    E.SubElement(r,'ConfigVersion').text=a['ConfigVersion']
    E.SubElement(r,'servo_out_enable').text=value
    E.ElementTree(r).write(p/name,encoding='utf-8',xml_declaration=True)
PY
    cleanup() {
        local previous_status=$?
        trap - EXIT
        if ! tool_command --setAppConf "$in_backup/disable.xml"; then
            echo 'Could not disable servo output. Disconnect controller power.' >&2
            exit 1
        fi
        if ! tool_command --getAppConf "$in_backup/app-after.xml"; then
            exit 1
        fi
        if ! docker exec -i "$tool_container" python3 - "$in_backup" <<'PY'
import os,sys,xml.etree.ElementTree as E
from pathlib import Path
p=Path(sys.argv[1])
def read(name):return {x.tag:x.text for x in E.parse(p/name).getroot()}
assert read('app-before.xml')==read('app-after.xml'), 'Application settings did not restore exactly'
for f in p.iterdir():os.chown(f,2002,2002)
print('Servo output disabled; application settings restored exactly.')
PY
        then
            exit 1
        fi
        exit "$previous_status"
    }
    trap cleanup EXIT
    tool_command --setAppConf "$in_backup/enable.xml"
    preview=false
fi

echo "Control session: $mode. ROS domain $domain. Drive limit: $max_erpm ERPM."
echo 'Steering starts disabled. Ctrl+C ends the session.'
exec_args=(-i)
if [[ -t 0 && -t 1 ]]; then exec_args+=(-t); fi
if [[ "$dashboard" == true ]]; then
    address=${STEERING_BRIDGE_ADDRESS:-127.0.0.1}
    bridge_port=${STEERING_BRIDGE_PORT:-8765}
    launch_file=manual_dashboard.launch.py
    launch_args=("preview:=$preview" port:=/dev/vesc "max_erpm:=$max_erpm"
                 "max_reverse_erpm:=$max_reverse_erpm" "address:=$address" "bridge_port:=$bridge_port")
else
    launch_file=drive.launch.py
    launch_args=("preview:=$preview" port:=/dev/vesc steering:=true steering_calibrated:=true
                 "steering_center:=$center" "steering_left:=$left" "steering_right:=$right"
                 "max_erpm:=$max_erpm" "max_reverse_erpm:=$max_reverse_erpm")
fi
docker exec "${exec_args[@]}" -e ROS_DOMAIN_ID="$domain" "$container" bash -lc \
    'source /opt/ros/jazzy/setup.bash; source /ros2_ws/install/setup.bash; exec ros2 launch car_drive "$@"' \
    bash "$launch_file" "${launch_args[@]}"
