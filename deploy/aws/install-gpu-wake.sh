#!/usr/bin/env bash
# AWS MAIN server, as root: switch the on-demand wake-up of the GPU server on or off (see gpu_wake.py).
#   sudo bash /opt/callsight/deploy/aws/install-gpu-wake.sh on i-0123456789abcdef0 eu-central-1
#   sudo bash /opt/callsight/deploy/aws/install-gpu-wake.sh off | status
# "on" needs the stack update that gives this server its AWS permission (callsight.yaml, MainRole). It tests that
# permission first and changes nothing when the test fails. Safe to run again.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 1; }
HERE=$(cd "$(dirname "$0")" && pwd)
CONF=/etc/callsight/gpu-wake.conf
UNIT=callsight-gpu-wake

case "${1:-status}" in
  on)
    ID=${2:-}; REGION=${3:-eu-central-1}
    [[ "$ID" =~ ^i-[0-9a-f]{8,17}$ ]] || { echo "second value = the GPU server's instance id (i-...)" >&2; exit 1; }
    [[ "$REGION" =~ ^[a-z]{2}(-[a-z]+)+-[0-9]$ ]] || { echo "third value = the AWS region" >&2; exit 1; }
    if ! python3 -c 'import boto3' 2>/dev/null; then
      export DEBIAN_FRONTEND=noninteractive
      apt-get update -q
      apt-get install -y -q python3-boto3
    fi
    GPU_INSTANCE_ID=$ID AWS_REGION=$REGION python3 "$HERE/gpu_wake.py" --check
    install -d /etc/callsight
    printf 'GPU_INSTANCE_ID=%s\nAWS_REGION=%s\n' "$ID" "$REGION" > "$CONF"
    install -m 644 "$HERE/$UNIT.service" "$HERE/$UNIT.timer" /etc/systemd/system/
    systemctl daemon-reload
    systemctl enable --now "$UNIT.timer"
    echo "on-demand wake-up: ON" ;;
  off)
    if [ -e "/etc/systemd/system/$UNIT.timer" ]; then systemctl disable --now "$UNIT.timer"; fi
    echo "on-demand wake-up: OFF (the AWS schedule must be on, or nothing starts the GPU server)" ;;
  status)
    systemctl is-active "$UNIT.timer" || true
    journalctl -u "$UNIT.service" --since "-24h" --no-pager -o short-iso | grep -v systemd | tail -60 || true ;;
  *) echo "usage: $0 on <instance-id> [region] | off | status" >&2; exit 2 ;;
esac
