#!/usr/bin/env bash
# Isolated preview has no USB mapping. Hardware requires an explicit flag.
set -euo pipefail
mode=--preview
limit=''
reverse=0.0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --preview|--hardware) mode=$1; shift ;;
        --max-erpm) limit=${2:?Supply an ERPM limit}; shift 2 ;;
        --max-reverse-erpm) reverse=${2:?Supply a reverse ERPM limit}; shift 2 ;;
        *) echo "Usage: bash $0 [--preview|--hardware] [--max-erpm N] [--max-reverse-erpm N]" >&2; exit 2 ;;
    esac
done
if [[ -z "$limit" ]]; then
    if [[ "$mode" == --preview ]]; then limit=1000.0; else limit=0.0; fi
fi
read -r limit reverse < <(python3 - "$limit" "$reverse" <<'PY'
import math,sys
values=[float(x) for x in sys.argv[1:]]
assert all(math.isfinite(x) and 0 <= x <= 20000 for x in values), 'Manual session ERPM ceilings must be within 0–20000'
print(*values)
PY
)
workspace=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
image=waterway/ros2-manual-dashboard:jazzy
patch_version=ros-v3.6.0-factory-check-v1
installed_patch=$(docker image inspect "$image" --format '{{index .Config.Labels "waterway.foxglove-client-allowlist-patch"}}' 2>/dev/null || true)
if [[ "$installed_patch" != "$patch_version" ]]; then
    docker build -f "$workspace/docker/manual-dashboard.Dockerfile" -t "$image" "$workspace/docker"
fi
image_id=$(docker image inspect "$image" --format '{{.Id}}')
container=ros2-manual-preview
device_args=()
if [[ "$mode" == --hardware ]]; then
    container=ros2-manual
    device=/dev/serial/by-id/usb-STMicroelectronics_ChibiOS_RT_Virtual_COM_Port_304-if00
    [[ -e "$device" ]] || { echo 'VESC USB device is absent.' >&2; exit 1; }
    device_args+=(--device "$device:/dev/vesc")
fi
if ! docker container inspect "$container" >/dev/null 2>&1; then
    docker create --name "$container" --init --network host \
        --mount "type=bind,src=$workspace,dst=/ros2_ws" \
        "${device_args[@]}" "$image" >/dev/null
elif [[ $(docker container inspect "$container" --format '{{.Image}}') != "$image_id" ]]; then
    echo "$container uses an older dashboard image. Stop and recreate that dashboard container before continuing." >&2
    exit 1
fi
address=${MANUAL_DASHBOARD_ADDRESS:-$(tailscale ip -4)}
bridge_port=${MANUAL_DASHBOARD_PORT:-8765}
default_domain=83
if [[ "$mode" == --hardware ]]; then default_domain=0; fi
domain=${MANUAL_DASHBOARD_DOMAIN:-$default_domain}
python3 - "$address" "$bridge_port" "$domain" <<'PY'
import ipaddress,socket,sys
address=str(ipaddress.ip_address(sys.argv[1]))
port=int(sys.argv[2]); domain=int(sys.argv[3])
assert 1 <= port <= 65535 and 0 <= domain <= 232
with socket.socket(socket.AF_INET6 if ':' in address else socket.AF_INET) as s:
    # A just-closed Foxglove connection can leave this port in TIME_WAIT.
    # Match the server's normal reuse behavior while rejecting live listeners.
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((address,port))
PY
echo "Foxglove connection: ws://$address:$bridge_port"
if [[ "$mode" == --preview ]]; then
    echo 'PREVIEW: simulated outputs only, no VESC driver.'
else
    echo "HARDWARE: starts disabled. Forward cap $limit ERPM; reverse cap $reverse ERPM."
fi
export STEERING_RUNTIME_CONTAINER="$container" STEERING_DASHBOARD=true
export STEERING_MAX_ERPM="$limit" STEERING_MAX_REVERSE_ERPM="$reverse"
export STEERING_BRIDGE_ADDRESS="$address" STEERING_BRIDGE_PORT="$bridge_port"
export STEERING_ROS_DOMAIN_ID="$domain"
bash "$workspace/tools/start_steering.sh" "$mode"
