# 小米 6 运行 RViz2，电脑远程显示

ROS 2 节点和 RViz2 都在小米 6 上运行，电脑通过 SSH X11 转发接收窗口。电脑不需要安装 ROS 2，也不需要配置跨电脑 DDS 发现。

2026-10-29 已在实机 ROS 2 Humble 和当前 Ubuntu 电脑上验证：RViz2 窗口显示正常，用户确认三维视图和菜单均可操作。

## 启动

从电脑图形桌面的终端执行，保持手机 USB 接电脑：

```bash
cd /home/myl/桌面/xiaomi6
./scripts/mi6-rviz2-remote.sh
```

默认连接 `sagit@172.16.42.1`。若使用 Wi-Fi，传入手机当前地址：

```bash
./scripts/mi6-rviz2-remote.sh 手机IP
```

输入手机 SSH 密码。首次连接按 SSH 提示核对主机身份；若身份变化，应先确认是否重新刷过系统。脚本不跳过主机身份检查、不保存密码。

载入配置时，配置文件路径属于手机：

```bash
./scripts/mi6-rviz2-remote.sh 172.16.42.1 -d /home/sagit/example.rviz
```

关闭 RViz2 窗口或在启动终端按 Ctrl+C 结束；断开 SSH 后需重新启动。USB 模式检测本机 `172.16.42.2` 并绑定该源地址，避免电脑 VPN 误接管连接。

## 不使用脚本

```bash
# 电脑图形桌面终端
ssh -X -b 172.16.42.2 sagit@172.16.42.1

# 以下在手机的 SSH 会话中执行
source /opt/ros/humble/setup.bash
echo "$DISPLAY"
QT_QPA_PLATFORM=xcb QT_X11_NO_MITSHM=1 rviz2
```

Wi-Fi 连接时去掉 `-b 172.16.42.2` 并替换手机地址。正常转发的 DISPLAY 类似 `localhost:10.0`，不要改为 `:0`；后者指向手机本地桌面。

手机已有 `xauth`，SSH 服务已启用 `X11Forwarding yes`，此次没有修改系统服务、驱动或全局 Qt 环境。脚本只在本次 RViz2 进程使用 `xcb`，关闭不适合跨主机的 Qt MIT-SHM 共享内存路径。

## 数据和性能

手机上的 ROS 节点与 RViz2 应使用同一个 ROS_DOMAIN_ID，并在需要时加载相同工作区的 setup.bash。自定义消息/插件也需要在手机 RViz2 环境中可用。本次手机现有基础环境 domain 为 0。

本次检查没有发现已运行的相机/IMU 数据发布节点；RViz2 窗口正常不代表传感器已接入 ROS。先在手机运行自己的发布节点，再在 RViz2 添加对应显示项，核对话题、Fixed Frame、TF 和 QoS。

远程 OpenGL 实测为手机端 `llvmpipe (LLVM 15.0.7, 128 bits)`，支持 OpenGL 4.5，属于 CPU 软件渲染。它不代表手机本地 Wayland 桌面失去 GPU 加速。大型点云或图像显示可能占用较多手机 CPU 和带宽，可先在 RViz2 Global Options 降低 Frame Rate；本次未修改默认配置或强行调整 GPU 驱动。

诊断日志在 `logs/ubuntu22/ros2-remote-20261029/`。本次仅打通远程窗口，没有安装电脑端 ROS，没有重编内核、刷机或更新发布包。准备电脑 ROS 环境时下载的未使用文件不属于运行依赖。

参考：[OpenSSH X11 转发](https://man.openbsd.org/ssh.1)、[ROS 2 Humble 环境设置](https://github.com/ros2/ros2_documentation/blob/humble/source/Tutorials/Beginner-CLI-Tools/Configuring-ROS2-Environment.rst)。

## 2026-11-19：手机 GPU 的 SSH 直连对照

保留原入口；加 `--gpu` 可用 `ssh -X -C` 转发窗口，同时用手机
VirtualGL EGL 渲染，启动前核验 `FD540`，并使用 `VGL_READBACK=sync`。

```bash
cd /home/myl/桌面/xiaomi6
./scripts/mi6-rviz2-remote.sh --gpu 10.15.179.32 -d /home/sagit/ws_carto/leap_live_mapping/remote.rviz
```

在当前 Wi-Fi 下短测直连约 3–5 FPS，没有比 VNC 更快；结果不能推广到所有网络。
现有 GPU+VNC 方案改为同步取图、目标 30 FPS，默认 GPU 频率下手机端
渲染/取图短测约 17 FPS，旧模式约 9 FPS；不是电脑端最终显示帧率或传感器频率。
日志：`logs/leap-rviz-gpu-20261119/`。没有发送运动命令或重启建图/录包。

## SSH 压缩画面模式（2026-11-19）

推荐试用下面的入口。它保留 SSH X11 的窗口、菜单和输入转发，手机上的
VirtualGL 使用 Adreno 540 渲染三维画面，再用 JPEG 传输画面；图像连接也
经过同一个 SSH 连接加密，不使用 VNC。电脑无需安装 ROS。

```bash
cd /home/myl/桌面/xiaomi6
./scripts/mi6-rviz2-remote.sh --gpu-jpeg 10.15.179.32 \
  -d /home/sagit/ws_carto/leap_live_mapping/remote.rviz
```

输入手机 SSH 密码即可。关闭窗口或按 Ctrl+C 退出。这个入口只打开 RViz2；
建图仍通过手机上的 `~/ws_carto/leap_live_mapping/manage.sh start` 单独启动。
如果手机 IP 改变，替换命令里的地址。

电脑当前支持 Linux x86-64，需要图形桌面、Python 3、SSH、C 编译器。
VirtualGL 3.1.5 客户端已解包在 `tools/rviz-remote/vgl-client/`，无需 sudo 安装。
配套许可文件在该目录 `usr/share/doc/virtualgl-3.1.5/`。手机需已有
`/opt/VirtualGL/bin/vglrun`；脚本会核验 FD540，而不是静默退回 CPU 渲染。

脚本只为本次客户端编译一个回环地址绑定适配器，客户端实际绑定地址
必须为 `127.0.0.1` 才允许继续。SSH 的远端图像转发也仅绑定回环地址，
没有新增局域网开放端口。客户端和隧道随本次命令退出；不修改系统服务。
主机身份检查、已有手机身份固定文件及密码输入方式与原入口相同。

短测均使用手机 `remote.rviz` 的 1024×720 窗口、目标 30 FPS：

| 方式 | 本次观察到的帧率 |
| --- | --- |
| GPU + 普通 SSH X11（同步取图） | 稳定阶段约 5–6 FPS，手机端传输统计 |
| GPU + JPEG + SSH | 稳定阶段约 11–12 FPS，电脑 VirtualGL 接收端统计 |

当前建图节点未运行，以上是简单场景、当前 Wi-Fi 下的短测；不是实际建图
负载的验收结果，也不是屏幕扫描刷新率。接收端统计不包含输入到画面的
端到端延迟。JPEG 有损压缩只影响显示，不改变雷达、IMU、TF 或地图数据。
关闭 SSH 的 zlib 压缩没有明确改善，因此默认仍保留 `-X -C`。
单独对照可在命令前加 `MI6_SSH_COMPRESSION=no`。

开启诊断可加 `MI6_VGL_PROFILE=1`，电脑接收日志位于
`~/.local/state/mi6-rviz-ssh/`。实测记录：
`logs/leap-rviz-gpu-20261119/ssh-transport-comparison.json`。
普通原始 X11 对照仍使用 `--gpu`。

协议与参数依据：[VirtualGL 官方配置说明](https://github.com/VirtualGL/virtualgl/blob/main/doc/advancedconfig.txt)。

用户已确认 SSH 压缩画面模式下“明显更流畅，显示正常”（三维视图拖动、缩放及菜单交互；当时未启动建图）。
