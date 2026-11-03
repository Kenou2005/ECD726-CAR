#!/usr/bin/env bash
# Connect Windows VESC Tool to the Jetson's USB VESC through an SSH tunnel.
# Starting this bridge does not run detection or send motor movement commands.
set -euo pipefail

container=vesc-firmware-tools
device=/dev/serial/by-id/usb-STMicroelectronics_ChibiOS_RT_Virtual_COM_Port_304-if00
tool=/work/build/vesc_tool_7_00/build/lin/vesc_tool_7.00
port=65102

if [[ ! -e "$device" ]]; then
    echo 'The VESC USB device is absent. Power the controller and connect USB.' >&2
    exit 1
fi

docker start "$container" >/dev/null
docker exec "$container" sh -c 'test -e /dev/ttyACM0 || ln -s /dev/vesc /dev/ttyACM0'
bridge_ip=$(docker inspect "$container" --format '{{with index .NetworkSettings.Networks "bridge"}}{{.IPAddress}}{{end}}')
if [[ -z "$bridge_ip" || "$bridge_ip" == 'invalid IP' ]]; then
    echo 'The updater container has no bridge IP address.' >&2
    exit 1
fi
jetson_ip=$(tailscale ip -4)

printf '\nLeave this Jetson terminal open. In Windows PowerShell run:\n\n'
printf 'ssh -N -L 127.0.0.1:%s:%s:%s Waterway@%s\n\n' "$port" "$bridge_ip" "$port" "$jetson_ip"
printf 'In Windows VESC Tool: Connection > TCP Client > 127.0.0.1, port %s > Connect.\n' "$port"
printf 'Choose the configuration or control panel needed for this session.\n'
printf 'Keep the motor and steering clear. This helper only opens the connection.\n'
printf 'After finishing/disconnecting VESC Tool, press Ctrl+C in both terminals.\n\n'

exec_args=(-i)
if [[ -t 0 && -t 1 ]]; then
    exec_args+=(-t)
fi
exec docker exec "${exec_args[@]}" "$container" "$tool" \
    --offscreen --vescPort /dev/ttyACM0 --tcpServer "$port" --retryConn
