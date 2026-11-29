# 构建与部署

本包保存源码和选中的现有运行文件，不包含完整 ROS 安装目录、内核、固件镜像、整机数据或私人地图。
不要执行全盘覆盖。现有手机继续用原安装位置，本次导出没有修改手机程序和服务。

## 现有手机：操作入口

README 中的命令直接调用已安装环境，无需先重新部署。
若只想在手机桌面显示 RViz，可把仓库复制到 `~/PhoneCar`，运行 `tools/phone-rviz.sh`。
原 `~/ws_carto`、`~/leap_bridge_ws`、`~/vslam` 和 `~/mi6_rviz_controls` 路径保留。

## 从源码重建：先准备依赖

基础是小米 6 R7 Ubuntu 22.04 ARM64、ROS 2 Humble。`environment/phone-packages.tsv` 为导出时已安装版本，
不是让另一台电脑直接全量安装的清单。电脑远程显示不需要 ROS，手机需要 ROS。

常见构建依赖包括 colcon、CMake、GCC/Clang14、Eigen、Ceres、Abseil、gflags、glog、Protobuf、
Lua、Boost、OpenCV、Pangolin 所需 OpenGL 开发库。以各项目 CMakeLists 和下列实机版本清单为准。
手机 Python 运行需要 rclpy、ROS 消息包、pyserial、aiohttp、numpy/OpenCV；测试另需 pytest/pytest-asyncio。
本次只整理和执行安全测试，没有替你重装软件或完整重编所有项目。

先分别备份手机已有目标目录，再将源码放回对应位置；建议先用 `rsync -an` 查看差异。
不要对工作空间根目录使用带 `--delete` 的同步命令，以免清掉原地图和 bag。

| 仓库内 | 手机路径 |
| --- | --- |
| `phone/leap_bridge_ws/` | `~/leap_bridge_ws/` |
| `phone/leap_live_mapping/` | `~/ws_carto/leap_live_mapping/` |
| `phone/ws_carto/src/` | `~/ws_carto/src/` |
| `phone/leap_bag_tools/` | `~/leap_bag_tools/` |
| `phone/vslam/` | `~/vslam/` |
| `scripts/mi6-rviz-controls/` | `~/mi6_rviz_controls/src/mi6_rviz_controls/` |
| `scripts/mi6-rviz-fastread.c` | `~/.local/lib/mi6-rviz/mi6-rviz-fastread.c` |
| `phone/system/` | 同目录结构的系统位置，仅人工核对后安装 |

### 串口与网页程序

`tools/run_service.sh` 从源码目录直接加载 Python 模块，不依赖必须保留旧 build/install。
需要 ROS overlay 时可构建：

```bash
source /opt/ros/humble/setup.bash
cd ~/leap_bridge_ws
colcon build --symlink-install --parallel-workers 1
```

服务模板保存在 `phone/leap_bridge_ws/deploy/`，实机实际单元另存 `phone/system/etc/systemd/system/`。
先检查用户、路径、串口设备、波特率和 `config/robot.yaml`；不要盲目同时安装多份服务。
`leap-ap` 保留历史源码，但默认不启用热点。本次没有启动任何车辆控制。

### Cartographer

源码已包含实机修改，不要再重复打旧补丁：

```bash
source /opt/ros/humble/setup.bash
cd ~/ws_carto
colcon build --symlink-install --parallel-workers 1 --cmake-args -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF
```

导出的 `config.lua`、`sensors.urdf`、`odom_guard.py`、`save.py` 和 RViz 配置共同使用，不能只拿一个 Lua 就声称完整还原。
外参仍是原配置，并非这次进行了新的实测标定。

### RViz 远程显示

电脑需要 Linux 图形桌面、Python GI/Gtk3/Cairo/GVnc；`tools/rviz-remote` 保留历史附带库及许可，
跨发行版优先使用电脑系统对应版本。手机需要 RViz2、VirtualGL/EGL、Xvfb、x11vnc、xauth 和 C++ 构建工具。

```bash
# 电脑上；它仅更新用户目录中的显示组件，实际使用前先备份
./phonecar.sh setup-rviz 手机IP
./phonecar.sh rviz 手机IP
```

`setup-rviz` 会编译 readback 库和自定义视图插件，不会安装 ROS 或启动建图。

### ORB-SLAM3 / Pangolin

实际选中的是 `~/vslam/src/ORB_SLAM3-clang`。未将旧 GCC 候选树当成当前版本。
`bin/build-phone.sh` 等旧诊断入口保留原样供查阅；本轮应使用 `build-clang-phone.sh`。

```bash
mkdir -p ~/vslam/logs ~/vslam/local ~/vslam/clang-bin
cp ~/PhoneCar/offline-assets/ORBvoc.txt.tar.gz ~/vslam/src/ORB_SLAM3-clang/Vocabulary/
cmake -S ~/vslam/src/Pangolin -B ~/vslam/src/Pangolin/build \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$HOME/vslam/local" \
  -DBUILD_EXAMPLES=OFF -DBUILD_PANGOLIN_PYTHON=OFF -DBUILD_PANGOLIN_VIDEO=OFF
cmake --build ~/vslam/src/Pangolin/build -j2
cmake --install ~/vslam/src/Pangolin/build
bash ~/vslam/bin/build-clang-phone.sh
ln -sfn "$HOME/vslam/clang-bin/mi6_mono" ~/vslam/bin/mi6_mono
ln -sfn "$HOME/vslam/src/ORB_SLAM3-clang" ~/vslam/active-project
```

相机输入、真实标定和限制见 `phone/vslam/README.txt`。新的运行输出留在手机，不进入 Git。

## DELTA 2C 独立雷达工具

源码在 `lidar/delta2c/`，包含接收端和电脑可视化窗口。电脑在组件目录创建 `.venv` 并安装 `requirements.txt`，
再从仓库根目录运行 `./phonecar.sh lidar --demo` 或 `./phonecar.sh lidar --config lidar/delta2c/config.json`。
手机端只需 Python 3 和 psmisc，无需安装 Qt/ROS；仓库位于 `~/PhoneCar` 时，SSH 配置 `remote_dir` 为 `PhoneCar/lidar/delta2c`。
按组件模板填写现场接线状态和串口路径，配置与抓包不进入 Git。完整安装、采集、重放和排查命令见 [雷达说明](../lidar/delta2c/README.md)。

## 运行文件恢复范围

`runtime/phone-runtime-arm64.tar.gz` 的原始路径前缀为 `runtime/`：
`vslam/local → ~/vslam/local`、`vslam/clang-bin → ~/vslam/clang-bin`、
`vslam/ORB_SLAM3-clang/lib → ~/vslam/src/ORB_SLAM3-clang/lib`、其 Thirdparty 子库同理；
`mi6_rviz_controls/install → ~/mi6_rviz_controls/install`。
其中 `home/.local/lib/mi6-rviz/libmi6-rviz-fastread.so` 对应手机同名用户目录。
补充归档 `platform-userspace-arm64.tar.gz` 中的 `system/usr/local/...` 是实际用户态辅助二进制。

先用 `python3 tools/maintenance/verify-package.py` 校验，再 `tar -tvf runtime/文件.tar.gz` 查看；
只在临时目录解压检查，根据上述映射人工恢复，不直接覆盖 `/` 或整个 `$HOME`。
恢复前必须保留原目标备份；非当前 ABI/发行版优先从源码构建。
这是应用恢复材料，不是整机可启动备份。
