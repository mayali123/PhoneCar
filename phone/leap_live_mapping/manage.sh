#!/usr/bin/env bash
set -eo pipefail
base=$(cd -- "$(dirname -- "$0")" && pwd)
usage() {
  echo '用法：./manage.sh start [--record] | status | save-stop'
  echo 'start 默认只建图；start --record 同时录制 ROS 2 bag。'
}
command=${1:-status}
if (( $# )); then shift; fi
case "$command" in
  start)
    record_args=()
    if (( $# )); then
      if (( $# != 1 )) || [[ $1 != --record ]]; then
        usage >&2; exit 2
      fi
      record_args=(--record)
    fi
    if systemctl --user is-active --quiet leap-live-mapping.service; then
      echo '建图已经在运行。'; exit 1
    fi
    systemd-run --user --unit=leap-live-mapping --collect \
      --property=TimeoutStopSec=35 --property=KillMode=control-group "$base/run.sh" "${record_args[@]}"
    if (( ${#record_args[@]} )); then
      echo '已请求启动建图，同时录制 ROS 2 bag。'
    else
      echo '已请求启动建图，不录制 ROS 2 bag。'
    fi
    ;;
  status)
    if (( $# )); then usage >&2; exit 2; fi
    systemctl --user --no-pager status leap-live-mapping.service
    ;;
  save-stop)
    if (( $# )); then usage >&2; exit 2; fi
    if ! systemctl --user is-active --quiet leap-live-mapping.service; then
      echo '无法保存：建图服务当前未运行，/finish_trajectory 不可用。' >&2
      echo '最近一轮目录（原文件保留）：' >&2
      readlink -f "$base/latest" >&2 || true
      echo '本次启动的最近日志：' >&2
      journalctl --user -b -u leap-live-mapping.service --no-pager -n 25 >&2
      echo '请先排查节点退出原因；重新建图使用 ./manage.sh start。' >&2
      exit 1
    fi
    source /opt/ros/humble/setup.bash
    source "$HOME/ws_carto/install/setup.bash"
    export ROS_DOMAIN_ID=0 ROS_LOCALHOST_ONLY=1
    python3 "$base/save.py"
    systemctl --user stop leap-live-mapping.service
    run=$(readlink -f "$base/latest")
    ros2 run cartographer_ros cartographer_pbstream_to_ros_map \
      -pbstream_filename "$run/map.pbstream" -map_filestem "$run/map" -resolution 0.05
    if [[ -d $run/bag ]]; then
      echo "地图与录包已保存到：$run"
    else
      echo "地图已保存到：$run（本轮未开启录包）"
    fi
    ;;
  --help|-h) usage;;
  *) usage >&2; exit 2;;
esac
