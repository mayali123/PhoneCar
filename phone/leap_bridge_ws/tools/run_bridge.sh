#!/bin/bash
set -e
bridge_workspace="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -n "${ROS_DISTRO:-}" ] && [ -f "/opt/ros/$ROS_DISTRO/setup.bash" ]; then
    source "/opt/ros/$ROS_DISTRO/setup.bash"
elif [ -f /opt/ros/humble/setup.bash ]; then
    source /opt/ros/humble/setup.bash
elif [ -f /opt/ros/jazzy/setup.bash ]; then
    source /opt/ros/jazzy/setup.bash
else
    echo 'ROS 2 environment not found. Install/source ROS 2 first.' >&2
    exit 1
fi
export PYTHONPATH="$bridge_workspace/src/leap_serial_bridge${PYTHONPATH:+:$PYTHONPATH}"
exec /usr/bin/python3 -m leap_serial_bridge.node --ros-args --params-file "$bridge_workspace/src/leap_serial_bridge/config/bridge.yaml" "$@"
