#!/usr/bin/env bash
set -eo pipefail
record=0
if (( $# )); then
  if (( $# != 1 )) || [[ $1 != --record ]]; then
    echo '用法：run.sh [--record]' >&2; exit 2
  fi
  record=1
fi
source /opt/ros/humble/setup.bash
source "$HOME/ws_carto/install/setup.bash"
export ROS_DOMAIN_ID=0 ROS_LOCALHOST_ONLY=1
base=$(cd -- "$(dirname -- "$0")" && pwd)
run=$(mktemp -d "$base/runs/$(date +%Y%m%d-%H%M%S)-XXXXXX")
cp "$base/config.lua" "$base/sensors.urdf" "$base/live.rviz" "$run/"
ln -sfn "$run" "$base/latest"
export LEAP_MAPPING_RUN="$run"
export LEAP_MAPPING_RECORD="$record"
printf '%s\n' "$record" > "$run/recording-enabled"
echo "Live mapping output: $run"
echo "ROS 2 bag recording enabled: $record"
exec ros2 launch "$base/launch.py"
