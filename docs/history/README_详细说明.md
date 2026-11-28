> 详细说明归档于 2026-11-20；历史 IP 按实际替换。日常命令见上级 README。

# 小米 6 小车：遥控、建图和远程 RViz2

在电脑上执行本目录的命令，小米 6 负责串口通信、ROS 2、Cartographer 建图和 RViz2 渲染，电脑显示 RViz2 窗口。你通过网页遥控小车。

本目录包含配套脚本、优化后的建图配置、网页遥控与串口桥源码，以及 Linux x86-64 的 VirtualGL 客户端。可整体复制到其他目录，无需依赖原来的 `xiaomi6` 工作区。

手机当前地址：`10.15.179.46`，SSH 用户为 `sagit`。IP 改变时，把下面命令中的 IP 一并替换。SSH 密码在终端输入，本目录不保存密码。

## 快速使用

先给小车通电，将小米 6 接到小车通讯 USB，确保电脑能通过网络连接手机。以下步骤均在**电脑终端**执行。

```bash
cd /home/myl/桌面/PhoneCar
```

### 1. 开始建图

```bash
./phonecar.sh start 10.15.179.46
```

使用手机现有优化配置，默认不录制 ROS 2 bag。命令返回后，建图仍在手机后台运行。

如果本轮需要同时保存雷达、IMU、里程计和 TF 的原始 ROS 数据，**用下面一条替代上面的开始命令**：

```bash
./phonecar.sh start --record 10.15.179.46
```

### 2. 打开 RViz2

在电脑图形桌面的终端执行：

```bash
./phonecar.sh rviz 10.15.179.46
```

默认使用**1280×720 窗口模式**：手机 Adreno 540 渲染 1280×720，电脑窗口按比例缩放。鼠标坐标自动映射；F11 切换全屏，Ctrl+Q 关闭。ROS、建图与 RViz2 均在手机运行，电脑只显示和处理输入。

手机使用快速 RGBA 读回、保持 BGRA 输出兼容；专用虚拟显示经回环地址上的 VNC 和 SSH 隧道传输。不会共享手机桌面，也不会公开监听 VNC 端口。关闭窗口不停止建图和遥控。

用户已确认全屏“明显流畅，菜单和鼠标准确”。当前场景手机侧约 28–29 FPS；这不是电脑收到的独立完整画面帧率，不承诺 2K 原生 60 FPS。原生 2K 的读回/搬运成本仍高，流畅模式用清晰度换速度。

本手机已安装组件。如另一台手机缺少组件，先运行一次：

```bash
./phonecar.sh setup-rviz 10.15.179.46
```

该命令备份、更新手机用户目录中的 RViz 显示脚本、取图库，并编译地图拖动方向插件；需要手机已有 `gcc`、`g++`、`cmake`、`colcon`、ROS Humble 的 RViz 开发文件、`libgl-dev`、`python3-yaml`、VirtualGL、Xvfb、x11vnc。保留建图配置、ROS 工作目录和用户文件。

电脑需要 Linux 图形桌面、Python3、GI/Gtk3、Cairo。优先使用系统 GtkVnc；本目录附带 Ubuntu 26.10 x86-64 的 GtkVnc 库和许可证。其他 Ubuntu/Debian 可安装：

```bash
sudo apt install python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-vnc-2.0
```

原来的 SSH + JPEG 窗口模式仍保留（默认 1024×720）：

```bash
./phonecar.sh rviz-direct 10.15.179.46
```

默认载入手机 `~/ws_carto/leap_live_mapping/remote.rviz`。流畅模式只生成会话副本调整窗口尺寸，不改原配置、传感器频率或建图参数。Fixed Frame 为 `map`，`Car Pose (base_link)` 显示车体位姿。技术依据、实测范围见 [全屏性能说明](docs/RVIZ_FULLSCREEN_PERFORMANCE.md)。

### 3. 网页遥控小车

按遥控设备所在网络选择地址：

| 连接方式 | 遥控网页 |
| --- | --- |
| 与小米 6 连接同一个热点或路由器 | <http://10.15.179.46:8080> |
| 连接小米 6 的 `Mi6-Car` 热点 | <http://192.168.6.1:8080> |

也可执行 `./phonecar.sh web 10.15.179.46` 显示地址。

确认地图和雷达点出现后，使用网页缓慢遥控，尤其要缓慢转弯。建图与显示脚本不会自行发送运动指令。

### 4. 结束并保存地图

先松开网页遥控，确认车已停止。在**另一个电脑终端**执行：

```bash
cd /home/myl/桌面/PhoneCar
./phonecar.sh stop 10.15.179.46
```

等待保存完成。该命令会结束轨迹、保存建图状态、停止建图并导出地图。

若提示建图服务未运行，请查看命令输出的日志；这时不会删除文件或伪报保存成功。当前版本已加入建图专用的里程计重复／倒序时间戳过滤，避免同一时间戳导致 Cartographer 退出。有效样本和原始 `/odom`、TF、遥控保持原样。

然后关闭 RViz2，或在其终端按 `Ctrl+C`。只关闭 RViz2 不会停止建图，也不会代替保存地图。

输出保存在手机：

```text
~/ws_carto/leap_live_mapping/runs/本轮日期时间-随机后缀/
~/ws_carto/leap_live_mapping/latest/    # 最近一轮的快捷路径
```

主要文件：`map.pgm`、`map.yaml`、`map.pbstream`。只有使用 `start --record` 开始的轮次才包含 `bag/`。

### 查看状态

```bash
./phonecar.sh status 10.15.179.46       # 建图服务
./phonecar.sh car-status 10.15.179.46   # 串口、网页遥控和热点服务
```

如果希望省略每次的 IP，可先执行：

```bash
export MI6_PHONE_HOST=10.15.179.46
./phonecar.sh start
./phonecar.sh rviz
# 采集结束、车已停止后，在另一终端执行 ./phonecar.sh stop
```

## 目录内容

```text
PhoneCar/
├── README.md
├── phonecar.sh                     电脑端统一操作入口
├── scripts/                        SSH + 手机 GPU 的 RViz2 显示脚本
├── tools/rviz-remote/vgl-client/    Linux x86-64 客户端及原始许可文件
├── phone/
│   ├── leap_live_mapping/          手机建图脚本、配置、补丁与回放工具
│   └── leap_bridge_ws/             网页遥控、串口桥、配置和服务模板
├── docs/SSH_RVIZ_HISTORY.md         历史优化说明，旧路径仅供参考
├── SOURCE_NOTES.json               来源及本次同步范围
└── SHA256SUMS                      本目录文件校验清单（不含自身）
```

`phone/` 是源码副本，便于查看和后续维护。日常使用 `phonecar.sh` 调用手机**已经安装**的程序，不会把这些副本自动覆盖到手机。

## 网页遥控程序在哪里

源码在 [`phone/leap_bridge_ws/`](phone/leap_bridge_ws/)，手机上的实际安装位置是 `~/leap_bridge_ws`。

| 文件 | 作用 |
| --- | --- |
| `src/leap_web_control/leap_web_control/static/index.html` | 遥控网页 |
| 同目录 `app.js`、`style.css` | 触摸双杆交互和页面样式 |
| `src/leap_web_control/leap_web_control/server.py`、`node.py` | 手机 HTTP/WebSocket 服务、ROS 接口 |
| `src/leap_serial_bridge/leap_serial_bridge/node.py` | 唯一的小车串口收发节点 |
| 同目录 `conversion.py` | 传感器与 TF 转换，包含 100 ns 时间精度修正 |
| `config/robot.yaml` | 串口、限速和超时配置 |
| `tools/carctl` | 手机上查看、启动、停止和重启遥控服务 |
| `deploy/` | systemd 服务和热点配置模板 |

手机上的 `leap-web.service` 和 `leap-serial.service` 承载遥控功能。串口由现有服务独占，不要同时运行第二个串口桥；本地源码无需在电脑上启动。

具体维护操作见 [`phone/leap_bridge_ws/docs/MAINTENANCE.md`](phone/leap_bridge_ws/docs/MAINTENANCE.md)。其中历史 IP、当时测试状态以文档日期为准，不代表当前实机状态。实际热点凭据未复制，只保留空密码模板。

## 新电脑的依赖

当前配套显示工具适用于 **Linux x86-64 图形桌面**。电脑无需安装 ROS 2。Ubuntu 上如缺依赖，可安装：

```bash
sudo apt install openssh-client python3 python3-gi gir1.2-gtk-vnc-2.0 gcc libc6-dev libx11-6 libxext6 libxv1 libgl1
```

VirtualGL 客户端已经附带，不需要安装到 `/opt`。运行时只为当前客户端编译回环地址适配器，图像流通过 SSH 加密，客户端不向局域网开放监听端口。

手机仍需已有 Ubuntu 22.04、ROS 2 Humble、`~/ws_carto/install/setup.bash`、Cartographer、RViz2、VirtualGL EGL、`xauth` 和当前小车服务。这个目录是操作及源码工具集，不是系统镜像或完整 ROS 安装包。

首次连接新电脑时按 SSH 提示核对手机身份。手机重刷后如出现身份变化，应先确认设备，不要直接关闭主机身份检查。

校验文件是否完整：

```bash
cd /home/myl/桌面/PhoneCar
sha256sum -c SHA256SUMS
```

## 原窗口模式提示 already running 时

新版脚本会识别客户端退出后遗留的桌面端口登记：确认没有实际监听后，
自动重建客户端，不需要手动杀进程。已补测异常退出后的重开、正常退出后的
重开，以及重复启动时保留原会话。

如果提示“这个桌面已经有本工具启动的 RViz2 会话”，说明已有会话正在运行。
先使用原窗口，或关闭原 RViz2／在原终端按 Ctrl+C 后，再执行
`./phonecar.sh rviz-direct 10.15.179.46`。脚本不会终止其他已运行的客户端。

## 来源与同步状态

- RViz2 脚本与建图配置：2026-11-19 当前本地工作区。
- 小车控制程序与建图运行脚本：已从手机 `10.15.179.46` 的实际工作目录读取，逐文件核验 SHA-256；保留本地的时间戳修正测试。
- 手机源码导出清单见 `PHONE_SOURCE_INVENTORY.json`。历史交接文档及本地辅助工具另外保留，日期与来源以对应文件为准。
- 未包含个人文件、录包、地图、SSH 密钥、密码、真实网络凭据、系统备份及 ROS 编译产物。
- 全屏优化已更新手机用户目录中的 RViz 显示组件；未改动建图参数、小车服务或用户文件，未发送运动指令。

2026-11-21 鼠标延迟修正：查看器改为直接使用 GVnc 解码，合并图像分块的刷新请求（最多 30 次/秒），只保留最新鼠标移动，按键按下/松开立即发送。地图旋转由用户目录 `~/mi6_rviz_controls` 中的 RViz 视图插件修正：按鼠标绕视图中心的角度旋转，顺时针拖动则地图顺时针转。中键／Shift＋左键平移、滚轮缩放保持标准行为；不反转菜单坐标，不改传感器、TF 或建图参数。临时会话副本启用 `Screen Space Rotation`，原 `remote.rviz` 保留。
