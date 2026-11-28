# LEAP 串口到 ROS 2 收发节点

接收小车 MAVLink UART（230400、8N1），发布 ROS 2 标准消息。默认以只读方式打开串口；网页部署的 config/robot.yaml 显式启用 enable_control 后，以独占读写方式增加 /cmd_vel 转发和超时零速度。完整网页部署说明见工作空间 README.md。兼容 Ubuntu 22.04 / ROS 2 Humble 和 Ubuntu 24.04 / ROS 2 Jazzy。

## 安装与启动

依赖为 rclpy、sensor_msgs、nav_msgs、geometry_msgs、std_msgs、diagnostic_msgs、tf2_ros、launch_ros。串口与协议解析仅使用 Python 标准库，无需 pyserial、pymavlink、micro-ROS Agent。

在工作空间根目录：

```bash
source /opt/ros/humble/setup.bash  # Ubuntu 24.04 使用 jazzy
colcon build --packages-select leap_serial_bridge --symlink-install
source install/setup.bash
ros2 launch leap_serial_bridge bridge.launch.py
```

没有 colcon 的手机也可从源码直接运行：

```bash
source /opt/ros/humble/setup.bash
cd ~/leap_bridge_ws
export PYTHONPATH="$PWD/src/leap_serial_bridge${PYTHONPATH:+:$PYTHONPATH}"
python3 -m leap_serial_bridge.node --ros-args --params-file src/leap_serial_bridge/config/bridge.yaml
```

停止用 Ctrl+C。节点退出会恢复原串口设置。USB 拔出后自动重连；默认使用 by-id 稳定路径，用户须有 dialout 权限。只允许一个进程接收此串口。设备配置可在 bridge.yaml 中修改，或用 `-p device:=/dev/ttyUSB0` 覆盖。

## 话题

| 话题 | ROS 2 类型 | 说明 |
|---|---|---|
| /imu | sensor_msgs/Imu | 四元数与同一 MCU 时刻的加速度/角速度，mg→m/s²，mrad/s→rad/s |
| /odom | nav_msgs/Odometry | 米、米/秒、弧度/秒；odom → base_link |
| /scan | sensor_msgs/LaserScan | 同一时间戳 5×72 分片组成 360 点，厘米→米 |
| /battery_state | sensor_msgs/BatteryState | 毫伏→伏，百分比→0–1，未知字段 NaN |
| /ultrasonic | sensor_msgs/Range | 厘米→米，未知/超范围值按 ROS 约定表达 |
| /wheel_rpm | std_msgs/Float32MultiArray | [左轮 RPM, 右轮 RPM] |
| /joint_states | sensor_msgs/JointState | 左右轮角速度 rad/s，不虚构关节位置 |
| /motion_busy | std_msgs/Bool | 固件运动忙标记 |
| /diagnostics | diagnostic_msgs/DiagnosticArray | 接收、CRC、重连、丢弃不完整扫描、话题频率 |
| /tf | tf2_msgs/TFMessage | 可关闭的 odom → base_link；不生成未知传感器外参 |

IMU、雷达、超声波使用 SensorDataQoS（best effort），其他数据 reliable。示例：

```bash
ros2 topic echo /imu --qos-reliability best_effort --once
ros2 topic echo /scan --qos-reliability best_effort --once
ros2 topic echo /diagnostics --once
```

## 数据语义与边界

- CRC 表和字段偏移来自上游 `leap_ros_mcu_driver` 提交 `806d2fa02de9085c8ef413f59dc9e421c88d51f5` 的生成头文件，protocol_schema.json 固定版本，记录来源。包含 235 种消息的 CRC 信息，仅为需要发布的消息解码字段；Wi-Fi 凭据消息不会解码、发布或记录。
- 串口参数设置后清空旧输入，再寻找经过 CRC 校验的完整帧。启动时丢弃的字节/候选与同步后 CRC 异常分别计数。损坏后逐字节重新同步；MAVLink 2 尾部零截断补齐后再解码。没有签名密钥时拒绝签名帧。
- 雷达按 MCU 时间戳组装，缺任一片整圈丢弃，避免拼接两圈。无回波为 +Inf，未知为 NaN；角度 0–359°。固件未提供逐束采集时间，time_increment 为 0，scan_time 为实际相邻圈时间戳间隔。
- **本节点针对该项目的固件**：源码将原生 ROS 的 FLU 运动变量直接填入 MAVLink，但 child_frame 标记为 BODY_FRD。这里保持与该固件 microros_publishers.cpp 的数值和方向一致，不按标签额外翻转 y/yaw。雷达也保持原生 ROS 发布器的角度索引方向。物理轴向与运动方向仍需实车验证，本节点不进行运动测试。
- MCU boot 时间通过首次接收时刻对齐 ROS 时间；没有硬件时间同步，不可据此声称已实现相机/IMU 标定或精确同步。重启时清除时间基准与传感器缓存。
- 固件里程计协方差缺省 NaN，节点提供明确的保守估计（不是标定结果）；IMU 协方差全零表示未知，缺失姿态时 orientation_covariance[0] 为 -1。
- 独立 bridge.launch.py 保持默认只读；网页部署使用两个 systemd 服务开机启动。此版本不改变小车固件或通信模式。

## 验证

```bash
source /opt/ros/jazzy/setup.bash
PYTHONPATH="$PWD/src/leap_serial_bridge:$PYTHONPATH" python3 -m pytest src/leap_serial_bridge/test -q
```

测试覆盖错误帧恢复、分段输入、MAVLink 2 零截断、帧内魔术字节、雷达缺片/跨圈、单位换算及串口设置恢复。现场接收测试结果位于工作空间 evidence 目录。

协议源：<https://github.com/czu963889306-dev/leap_ros_mcu_driver>。ROS 消息定义：<https://github.com/ros2/common_interfaces>。串口格式：<https://mavlink.io/en/guide/serialization.html>。
