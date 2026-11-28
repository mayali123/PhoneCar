#!/usr/bin/env bash
# Native display on the phone. Does not start mapping or send motion commands.
set -eo pipefail
python3 -c 'from pathlib import Path; assert b"xiaomi,sagit" in Path("/sys/firmware/devicetree/base/compatible").read_bytes().split(bytes([0])), "Run on Xiaomi Mi 6"'
if [[ -z ${DISPLAY:-} && -z ${WAYLAND_DISPLAY:-} ]]; then
    echo '请在手机已登录桌面的终端运行；当前没有可用图形会话。' >&2
    exit 2
fi
source /opt/ros/humble/setup.bash
source "$HOME/ws_carto/install/setup.bash"
if [[ -f $HOME/mi6_rviz_controls/install/setup.bash ]]; then
    source "$HOME/mi6_rviz_controls/install/setup.bash"
fi
export ROS_DOMAIN_ID=0 ROS_LOCALHOST_ONLY=1
export QT_QPA_PLATFORM=xcb
exec rviz2 -d "${1:-$HOME/ws_carto/leap_live_mapping/live.rviz}"
