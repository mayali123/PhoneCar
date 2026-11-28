#!/bin/bash
set -euo pipefail
cd "$HOME/vslam"
src="$HOME/vslam/src/ORB_SLAM3"
if [ -e "$HOME/vslam/active-project" ]; then src="$(readlink -f "$HOME/vslam/active-project")"; fi
export LD_LIBRARY_PATH="$HOME/vslam/local/lib:$src/lib:$src/Thirdparty/DBoW2/lib:$src/Thirdparty/g2o/lib:${LD_LIBRARY_PATH:-}"
case "${1:-status}" in
 start)
  test -x bin/mi6_mono || { echo 'ORB-SLAM3 尚未编译完成'; exit 1; }
  test -f config/calibration.json || { echo '先完成相机实测标定，不能套用其他相机内参'; exit 1; }
  python3 -c 'import json; from pathlib import Path; assert json.loads(Path("config/calibration.json").read_text())["accepted"]'
  if systemctl --user is-active --quiet mi6-orbslam3; then echo 'VSLAM 已运行'; exit 0; fi
  if [ -n "${2:-}" ]; then
   /usr/bin/python3 - "$2" <<'PYCODE'
import ipaddress,json,sys,urllib.request
from pathlib import Path
ip=str(ipaddress.IPv4Address(sys.argv[1]))
info=json.loads(urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://'+ip+'/api/handshake',timeout=5).read())
expected=json.loads((Path.home()/'vslam/config/calibration.json').read_text()).get('camera_name')
assert info.get('ok') and (not expected or info.get('name')==expected),'相机与当前标定配置不匹配'
PYCODE
   if systemctl --user is-active --quiet mi6-vslam-camera; then
    current=$(/usr/bin/python3 -c 'import json,urllib.request; print(json.loads(urllib.request.urlopen("http://127.0.0.1:8767/status",timeout=3).read()).get("source_url",""))' 2>/dev/null || true)
    if [ "$current" != "http://$2:81/" ]; then systemctl --user stop mi6-vslam-camera; fi
   fi
  fi
  if ! systemctl --user is-active --quiet mi6-vslam-camera; then
   test -n "${2:-}" || { echo '用法：./manage.sh start 相机IP'; exit 1; }
   systemd-run --user --collect --unit=mi6-vslam-camera /usr/bin/python3 "$HOME/vslam/camera_feed.py" --url "http://$2:81/"
  fi
  run="$HOME/vslam/runs/$(date +%Y%m%d-%H%M%S)"; mkdir -p "$run"
  cp config/camera.yaml "$run/camera.yaml"
  printf '\nSystem.SaveAtlasToFile: "atlas"\n' >> "$run/camera.yaml"
  cp config/calibration.json "$run/calibration.json"
  ln -sfn "$run" latest
  ln -sfn "$run/status.json" status.json
  systemd-run --user --collect --unit=mi6-orbslam3 --working-directory="$run" --setenv="LD_LIBRARY_PATH=$LD_LIBRARY_PATH" --setenv="MI6_ORB_SOURCE=$src" --setenv=MI6_ORB_DIAGNOSTICS=1 --property=KillSignal=SIGINT --property=TimeoutStopSec=120 /bin/bash -c 'exec "$HOME/vslam/bin/mi6_mono" "$MI6_ORB_SOURCE/Vocabulary/ORBvoc.txt" "$PWD/camera.yaml" live "$HOME/vslam/camera.sock" "$PWD" 0 > "$PWD/slam.log" 2>&1'
  echo "VSLAM 已启动，结果目录：$run"
  echo '手机浏览器查看：http://127.0.0.1:8767/ 。由你缓慢移动相机；程序不发送小车控制指令。'
  ;;
 stop|save-stop)
  systemctl --user stop mi6-orbslam3
  run="$(readlink -f latest)"
  if [ -s "$run/atlas.osa" ] && [ -s "$run/KeyFrameTrajectory.txt" ]; then
   echo "已保存稀疏地图和关键帧轨迹：$run"
  else
   echo "已停止，但尚无有效地图/轨迹；请查看 $run/slam.log 和 summary.json"; exit 1
  fi
  ;;
 status)
  systemctl --user is-active mi6-vslam-camera mi6-orbslam3 || true
  test ! -f status.json || cat status.json
  ;;
 ros)
  set +u
  source /opt/ros/humble/setup.bash
  set -u
  export ROS_DOMAIN_ID=0 ROS_LOCALHOST_ONLY=1
  exec /usr/bin/python3 "$HOME/vslam/ros_pose.py"
  ;;
 *) echo './manage.sh start 相机IP | status | save-stop | ros'; exit 2;;
esac
