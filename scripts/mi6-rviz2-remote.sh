#!/usr/bin/env bash
# RViz2 and ROS run on the phone; X11 and optional JPEG images travel via SSH.
set -euo pipefail
gpu=0
jpeg=0
if [[ "${1:-}" == --gpu-jpeg ]]; then gpu=1; jpeg=1; shift
elif [[ "${1:-}" == --gpu ]]; then gpu=1; shift; fi
workspace=$(cd -- "$(dirname -- "$0")/.." && pwd)

if [[ "${1:-}" == --help || "${1:-}" == -h ]]; then
    cat <<'EOF'
用法：mi6-rviz2-remote.sh [--gpu | --gpu-jpeg] [手机IP] [RViz2参数...]
例如：mi6-rviz2-remote.sh 172.16.42.1
      mi6-rviz2-remote.sh 10.61.104.126 -d /home/sagit/example.rviz
      mi6-rviz2-remote.sh --gpu 10.15.179.32 -d /home/sagit/ws_carto/leap_live_mapping/remote.rviz
      mi6-rviz2-remote.sh --gpu-jpeg 10.15.179.32 -d /home/sagit/ws_carto/leap_live_mapping/remote.rviz
从电脑图形桌面的终端运行。电脑无需安装 ROS，手机需已安装 RViz2 和 xauth。
默认用户 sagit、ROS 版本 humble；可用 MI6_SSH_USER、MI6_ROS_DISTRO 覆盖。
可选 MI6_SSH_BIND、MI6_SSH_KNOWN_HOSTS 指定源地址和已有主机身份文件。
--gpu 使用手机 VirtualGL EGL/FD540，同步取图；不指定则保留普通 X11 方式。
--gpu-jpeg 使用手机 GPU，并把压缩三维画面经同一 SSH 隧道传输（Linux 电脑）。
Ctrl+C 或关闭 RViz2 窗口即可结束。
EOF
    exit 0
fi

if [[ -z "${DISPLAY:-}" ]]; then
    echo '电脑没有 DISPLAY。请从电脑图形桌面的终端运行；Windows 需要先运行 X Server。' >&2
    exit 1
fi
command -v ssh >/dev/null
phone_host=${1:-172.16.42.1}
if (( $# )); then shift; fi
if [[ "$phone_host" == -* || ! "$phone_host" =~ ^[a-zA-Z0-9._:-]+$ ]]; then
    echo '手机地址格式不正确。' >&2
    exit 2
fi
ros_distro=${MI6_ROS_DISTRO:-humble}
if [[ ! "$ros_distro" =~ ^[a-zA-Z0-9_-]+$ ]]; then
    echo 'ROS 版本名称格式不正确。' >&2
    exit 2
fi

ssh_args=(-X -T -o ConnectTimeout=10 -o ServerAliveInterval=15 -o ServerAliveCountMax=2)
if [[ "${MI6_SSH_COMPRESSION:-yes}" == yes ]]; then ssh_args=(-C "${ssh_args[@]}");
elif [[ "${MI6_SSH_COMPRESSION:-}" != no ]]; then echo 'MI6_SSH_COMPRESSION 必须为 yes/no。' >&2; exit 2; fi
source_ip=${MI6_SSH_BIND:-}
if [[ -z "$source_ip" && "$phone_host" == 172.16.42.1 ]] && command -v ip >/dev/null; then
    if ip -o -4 address show | awk '{print $4}' | grep -q '^172\.16\.42\.2/'; then
        source_ip=172.16.42.2
    fi
fi
if [[ -n "$source_ip" ]]; then ssh_args+=(-b "$source_ip"); fi
if [[ -n "${MI6_SSH_KNOWN_HOSTS:-}" ]]; then
    ssh_args+=(-o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$MI6_SSH_KNOWN_HOSTS")
else
    pin="$workspace/secrets/ubuntu22-r6-flash-20261115-known-hosts"
    if [[ -f "$pin" ]]; then
        ssh_args+=(-o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$pin" -o HostKeyAlias=172.16.42.1)
    fi
fi
if [[ -n "${MI6_SSH_HOST_KEY_ALIAS:-}" ]]; then ssh_args+=(-o "HostKeyAlias=$MI6_SSH_HOST_KEY_ALIAS"); fi

printf -v setup_path '%q' "/opt/ros/$ros_distro/setup.bash"
remote_command="set -e; test -n \"\${DISPLAY:-}\" || { echo 'SSH X11 转发未建立，请检查电脑 X Server、手机 xauth 和 sshd X11Forwarding。' >&2; exit 1; }; source $setup_path; export QT_QPA_PLATFORM=xcb QT_X11_NO_MITSHM=1"
if (( gpu )); then
    if [[ "${MI6_RVIZ_FAST_READBACK:-0}" == 1 ]]; then
        remote_command+='; export MI6_RVIZ_FAST_READBACK=1 VGL_FORCEALPHA=1 VGL_GLLIB="$HOME/.local/lib/mi6-rviz/libmi6-rviz-fastread.so"; test -r "$VGL_GLLIB" || { echo "缺少手机端快速取图适配库。" >&2; exit 1; }'
    fi
    remote_command+='; unset LIBGL_ALWAYS_SOFTWARE LIBGL_ALWAYS_INDIRECT; export VGL_READBACK=sync VGL_FPS=30 VGL_SPOIL=1 QT_AUTO_SCREEN_SCALE_FACTOR=0 QT_SCALE_FACTOR=1 ROS_DOMAIN_ID=0 ROS_LOCALHOST_ONLY=1 vblank_mode=0; gpu_probe=$(/opt/VirtualGL/bin/vglrun -d egl0 -c proxy glxinfo -B); if [[ $gpu_probe != *FD540* ]]; then printf "%s\n" "$gpu_probe"; echo "手机 GPU 核验失败，已停止。" >&2; exit 1; fi; echo "手机 Adreno 540 已核验；SSH X11 图形转发。"'
    if [[ "${MI6_VGL_PROFILE:-}" == 1 ]]; then remote_command+='; export VGL_PROFILE=1'; fi
    if (( jpeg )); then
        remote_command+='; exec /opt/VirtualGL/bin/vglrun -d egl0 -c jpeg -q 80 -samp 1x -np 2 rviz2'
    else
        remote_command+='; exec /opt/VirtualGL/bin/vglrun -d egl0 -c proxy rviz2'
    fi
else
    remote_command+='; exec rviz2'
fi
if (( $# )); then
    printf -v rviz_args ' %q' "$@"
    remote_command+="$rviz_args"
fi
printf -v quoted_command '%q' "$remote_command"
echo "连接 ${MI6_SSH_USER:-sagit}@$phone_host：RViz2 在手机运行，窗口显示到本机。"
if (( jpeg )); then
    exec python3 "$workspace/scripts/mi6-vgl-ssh.py" ssh "${ssh_args[@]}" "${MI6_SSH_USER:-sagit}@$phone_host" "bash -lc $quoted_command"
fi
exec ssh "${ssh_args[@]}" "${MI6_SSH_USER:-sagit}@$phone_host" "bash -lc $quoted_command"
