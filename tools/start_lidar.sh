#!/usr/bin/env bash
# Ethernet sensor only: no USB mappings, drive startup or network configuration.
set -euo pipefail
workspace=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
ip=192.168.0.10
frame=laser
domain=${ROS_DOMAIN_ID:-0}
address=${LIDAR_BRIDGE_ADDRESS:-}
bridge_port=${LIDAR_BRIDGE_PORT:-8765}
viewer=true
build_only=false
while [[ $# -gt 0 ]]; do
    case "$1" in
        --ip) ip=${2:?Supply the LiDAR IPv4 address}; shift 2 ;;
        --frame) frame=${2:?Supply the scan frame}; shift 2 ;;
        --domain) domain=${2:?Supply the ROS domain}; shift 2 ;;
        --address) address=${2:?Supply the bridge bind address}; shift 2 ;;
        --bridge-port) bridge_port=${2:?Supply the bridge port}; shift 2 ;;
        --no-viewer) viewer=false; shift ;;
        --build-only) build_only=true; shift ;;
        -h|--help)
            echo "Usage: bash $0 [--build-only] [--ip IPv4] [--frame laser] [--domain 0]"
            echo '       [--no-viewer] [--address IPv4] [--bridge-port 8765]'
            exit 0 ;;
        *) echo "Unknown option: $1 (use --help)" >&2; exit 2 ;;
    esac
done
if [[ -z "$address" ]]; then
    address=$(tailscale ip -4 2>/dev/null || true)
    address=${address:-127.0.0.1}
fi
python3 - "$ip" "$frame" "$domain" "$address" "$bridge_port" <<'PY'
import ipaddress, re, sys
ipaddress.IPv4Address(sys.argv[1])
assert re.fullmatch(r'[A-Za-z][A-Za-z0-9_/]*', sys.argv[2]), 'Invalid scan frame'
assert 0 <= int(sys.argv[3]) <= 232, 'ROS domain must be 0–232'
ipaddress.IPv4Address(sys.argv[4])
assert 1 <= int(sys.argv[5]) <= 65535, 'Invalid bridge port'
PY
base=waterway/ros2-manual-dashboard:jazzy
patch_version=ros-v3.6.0-factory-check-v1
installed_patch=$(docker image inspect "$base" --format '{{index .Config.Labels "waterway.foxglove-client-allowlist-patch"}}' 2>/dev/null || true)
if [[ "$installed_patch" != "$patch_version" ]]; then
    docker build -f "$workspace/docker/manual-dashboard.Dockerfile" -t "$base" "$workspace/docker"
fi
image=waterway/ros2-lidar:jazzy
# Docker reuses unchanged layers while including any updated launch/config files.
docker build -f "$workspace/docker/lidar.Dockerfile" -t "$image" "$workspace"
if [[ "$build_only" == true ]]; then
    echo 'LiDAR image built. No sensor, bridge or drive processes were started.'
    exit 0
fi
if docker container inspect ros2-lidar >/dev/null 2>&1; then
    echo 'ros2-lidar already exists. Stop that session before starting another.' >&2
    exit 1
fi
if [[ "$viewer" == true ]]; then
    python3 - "$address" "$bridge_port" <<'PY'
import socket, sys
try:
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((sys.argv[1], int(sys.argv[2])))
except OSError as exc:
    raise SystemExit(f'Bridge address/port unavailable: {exc}. '
                     'With the manual dashboard, use --no-viewer on the same ROS domain.')
PY
    echo "Foxglove: ws://$address:$bridge_port ; 3D panel fixed frame: $frame ; topic: /scan"
fi
echo "LiDAR $ip:10940, ROS domain $domain. Ctrl+C stops this sensor session."
exec docker run --rm --init --name ros2-lidar --network host \
    -e "ROS_DOMAIN_ID=$domain" "$image" bash -c \
    'source /opt/ros/jazzy/setup.bash && source /opt/car_lidar_ws/install/setup.bash && exec ros2 launch car_lidar ust10lx.launch.py "$@"' \
    lidar "ip_address:=$ip" "frame:=$frame" "viewer:=$viewer" \
    "address:=$address" "bridge_port:=$bridge_port"
