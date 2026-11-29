#!/usr/bin/env bash
# PC-side entry. setup-rviz only updates display helpers; no motion commands.
set -euo pipefail
base=$(cd -- "$(dirname -- "$0")" && pwd)
usage() {
    cat <<'EOF'
用法：./phonecar.sh 操作 [手机IP]
  start [IP]           开始建图，默认不录包
  start --record [IP]  开始建图并录制 ROS 2 bag
  stop [IP]            结束建图并保存地图（先自行松开遥控停车）
  status [IP]          查看建图状态
  rviz [IP]            打开优化版 RViz2（默认窗口，手机 720p）
  rviz-direct [IP]     原版 SSH + JPEG 窗口
  setup-rviz [IP]      安装/更新手机用户目录中的 RViz 显示组件
  car-status [IP]      查看手机的遥控/串口/热点服务状态
  web [IP]             显示网页遥控地址
  lidar [选项]        DELTA 2C 点云（--demo 演示；--config 配置路径）
默认 IP：172.16.42.1；也可设置 MI6_PHONE_HOST。
从电脑终端执行；rviz 需要 Linux x86-64 图形桌面。
EOF
}
action=${1:---help}
if (( $# )); then shift; fi
if [[ $action == --help || $action == -h ]]; then usage; exit 0; fi
if [[ $action == lidar ]]; then
    exec bash "$base/lidar/delta2c/start_live_view.sh" "$@"
fi
record=0
if [[ $action == start && ${1:-} == --record ]]; then record=1; shift; fi
host=${1:-${MI6_PHONE_HOST:-172.16.42.1}}
if (( $# > 1 )) || [[ ! $host =~ ^[a-zA-Z0-9][a-zA-Z0-9._:-]*$ ]]; then
    echo '参数或手机地址不正确。' >&2; usage >&2; exit 2
fi
case $action in
    start)
        remote='cd ~/ws_carto/leap_live_mapping && ./manage.sh start'
        if (( record )); then remote+=' --record'; fi ;;
    stop) remote='cd ~/ws_carto/leap_live_mapping && ./manage.sh save-stop' ;;
    status) remote='cd ~/ws_carto/leap_live_mapping && ./manage.sh status' ;;
    car-status) remote='~/leap_bridge_ws/tools/carctl status' ;;
    rviz)
        exec python3 "$base/scripts/mi6-rviz2-lowlatency.py" "$host" --scaled ;;
    setup-rviz)
        exec python3 "$base/scripts/mi6-rviz-setup.py" "$host" ;;
    rviz-direct)
        exec bash "$base/scripts/mi6-rviz2-remote.sh" --gpu-jpeg "$host" \
            -d /home/sagit/ws_carto/leap_live_mapping/remote.rviz ;;
    web)
        printf '网页遥控： http://%s:8080\n' "$host"
        exit 0 ;;
    *) echo "未知操作：$action" >&2; usage >&2; exit 2 ;;
esac
ssh_options=(-t -o ConnectTimeout=10 -o ServerAliveInterval=15 -o ServerAliveCountMax=2)
if [[ -n ${MI6_SSH_BIND:-} ]]; then ssh_options+=(-b "$MI6_SSH_BIND"); fi
if [[ -n ${MI6_SSH_KNOWN_HOSTS:-} ]]; then
    ssh_options+=(-o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$MI6_SSH_KNOWN_HOSTS")
fi
if [[ -n ${MI6_SSH_HOST_KEY_ALIAS:-} ]]; then
    ssh_options+=(-o "HostKeyAlias=$MI6_SSH_HOST_KEY_ALIAS")
fi
exec ssh "${ssh_options[@]}" "sagit@$host" "$remote"
