#!/bin/bash
set -e
bridge_workspace="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
case "${1:-}" in
  serial) module=leap_serial_bridge.node ;;
  web) module=leap_web_control.node ;;
  *) echo 'Usage: run_service.sh serial|web [ROS arguments]' >&2; exit 2 ;;
esac
shift
if [ -f /opt/ros/humble/setup.bash ]; then
  source /opt/ros/humble/setup.bash
elif [ -f /opt/ros/jazzy/setup.bash ]; then
  source /opt/ros/jazzy/setup.bash
else
  echo 'ROS 2 not found' >&2; exit 1
fi
export PYTHONPATH="$bridge_workspace/src/leap_serial_bridge:$bridge_workspace/src/leap_web_control${PYTHONPATH:+:$PYTHONPATH}"
exec "${LEAP_PYTHON:-/usr/bin/python3}" -m "$module" --ros-args --params-file "$bridge_workspace/config/robot.yaml" "$@"
