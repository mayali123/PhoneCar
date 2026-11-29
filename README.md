# PhoneCar · 小米 6 小车软件

从 **2026-11-29 实际运行的小米 6** 导出的程序、参数、服务和构建源码。
包括串口协议与传感器接收、网页遥控、优化过的 Cartographer 建图、录包/回放、
手机本机 RViz2、电脑远程 RViz2、ESP32 相机和 ORB-SLAM3 单目 VSLAM。
另包含 DELTA 2C PRO 独立串口诊断、离线分析和实时二维点云查看器。

手机保持当前 R7 Ubuntu 22.04 / ROS 2 Humble。此仓库不是刷机镜像，不会清空用户数据。
内核、设备树和内核驱动继续在 [R7 仓库](https://github.com/mayali123/sagit_xiaomi6_Ubuntu22) 维护。

## 常用命令

手机终端（或 SSH 登录后）：

```bash
cd ~/ws_carto/leap_live_mapping
./manage.sh start           # 开始建图，默认不录包
# ./manage.sh start --record  # 需要录包时用这条
./manage.sh status
./manage.sh save-stop       # 自行停车后保存地图并结束
```

电脑打开优化版 RViz2（替换手机 IP；默认窗口，F11 全屏）：

```bash
cd ~/桌面/PhoneCar
./phonecar.sh rviz 10.229.163.90
```

网页遥控：`http://手机IP:8080`。串口/遥控状态：`./phonecar.sh car-status 手机IP`。
手机本机显示：在手机桌面终端运行 `~/PhoneCar/tools/phone-rviz.sh`。
此显示入口不会启动建图或控制小车。

VSLAM：手机执行 `cd ~/vslam && ./manage.sh start 相机IP`；
结束用 `./manage.sh save-stop`。详见 [相机与 VSLAM](phone/vslam/README.txt)。

DELTA 2C 雷达点云（电脑）：

```bash
python3 -m venv lidar/delta2c/.venv
lidar/delta2c/.venv/bin/python -m pip install -r lidar/delta2c/requirements.txt
./phonecar.sh lidar --demo
# 实际串口/SSH 配置见组件说明，演示不访问硬件
# ./phonecar.sh lidar --config lidar/delta2c/config.json
```

[雷达工具完整说明](lidar/delta2c/README.md)。支持本地串口或 SSH 接收，不会启动小车运动或建图；
测距精度和方向仍需实物核验。

## 目录

| 路径 | 内容 |
| --- | --- |
| `phone/leap_bridge_ws` | 串口收发、CRC/解析、雷达/IMU/里程计、网页遥控、看门狗、服务模板、测试 |
| `phone/ws_carto/src` | 实机使用的 Cartographer、Cartographer ROS 源码，含本地修改 |
| `phone/leap_live_mapping` | 优化参数、TF、里程计保护、开始/保存、录包和回放 |
| `phone/leap_bag_tools` | 离线数据检查、轨迹导出、建图参数评估工具 |
| `phone/vslam` | 相机流、标定、ROS 位姿、实际选用 ORB-SLAM3-clang 与 Pangolin 源码 |
| `scripts` | 电脑 RViz 显示、鼠标/缩放优化、相机发现、自定义视图插件源码 |
| `lidar/delta2c` | DELTA 2C PRO 采集、协议解析、实时点云、合成演示和测试 |
| `phone/system` | 实机 IMU/相机用户态工具、服务与 udev 配置；内核仍归 R7 仓库 |
| `environment` | 实机软件版本与平台代码引用 |
| `offline-assets`, `runtime` | 词袋及必要运行文件，随完整交接包提供，Git 忽略大文件 |

源码与实机路径、哈希对应关系见 `SOURCE_MAP.json`。
[构建与部署](docs/BUILD_AND_DEPLOY.md) · [组件与数据流](docs/ARCHITECTURE.md) ·
[Git 管理](docs/GIT_WORKFLOW.md) · [验证范围](VALIDATION.md) · [许可证](THIRD_PARTY.md)。

源码包不含个人照片、录音、地图、ROS bag、聊天/登录数据、SSH 密钥或 Wi-Fi 密码。
旧文档放在 `docs/history/`，其中的旧 IP、日期和历史验收不代表本轮新测试。
本次整理没有重新进行实车运动、完整 SLAM 运行或全部源码重编译；具体已做检查见验证记录。
