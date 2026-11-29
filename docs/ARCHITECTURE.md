# 组件与数据流

小车 MCU → USB-C/串口 → `leap_serial_bridge` → ROS 2 传感器与车体数据。
网页 → `leap_web_control` → `/cmd_vel` → 串口控制；协议、所有权、超时停车保护均保留。

Cartographer 使用 `/scan`、`/imu` 和 `/leap_mapping/odom`。`odom_guard.py` 检查原始 `/odom` 后输出建图用里程计。
TF 为 `map → odom → base_link → laser_frame/imu_link`；`sensors.urdf` 保留实际配置。
桥接统一 100 ns 时间精度，建图显示不用额外的任意时间平移。
默认不录包；`--record` 同时录 `/scan /imu /odom /tf /tf_static`。
`save-stop` 保存 pbstream、PGM、YAML，历史 runs/地图/bag 不进入 Git。

电脑 RViz 路线：手机 GPU 渲染 → VirtualGL/Xvfb/x11vnc → SSH 回环隧道 → 电脑 GVnc/Gtk 缩放窗口。
包含 readback、输入事件合并与顺时针拖动插件。当前保留的是回退后的非 H.264 显示路线。
手机本机路线：手机已登录桌面的终端 → `tools/phone-rviz.sh` → 本机 RViz；不经过远程窗口。

ESP32-S3 相机通过同一个 2.4 GHz Wi-Fi 的 MJPEG 网络流接入 `camera_feed.py`，不通过底盘串口传图。
ORB-SLAM3 读取单个采集进程的最新图像，`ros_pose.py` 发布位姿、轨迹与当前跟踪点。
当前单目 VSLAM 未融合 IMU、没有米制尺度保证；不等于 Cartographer 的二维栅格建图。
相机实测标定随源码保留，原始标定照片不在包里。更换镜头、分辨率或相机后需重新标定。

`phone/system` 中的 IMU 是手机自身传感器工具；小车 `/imu` 来自底盘串口，两者不能当成同一个传感器。
本包没有新增传感器融合、改频率或声称完成相机/IMU 时空标定。

`lidar/delta2c` 是独立 DELTA 2C PRO 调试链路：雷达 TX → USB 转 TTL RX → Linux/Ubuntu 手机被动接收 → 本地或 SSH NDJSON → 电脑 Qt 二维点云。
保留原始字节、校验和与时间日志。它不发布 ROS `/scan`、不控制电机、不发送小车指令，也未接入现有 Cartographer 链路。
模拟演示带有明确标识，不作为硬件验收。入口为 `./phonecar.sh lidar`，组件说明涵盖接线、配置与测试。

`leap-ap` 历史源码保留供维护，实机当前 disabled，本次不启用 AP；默认通过现有 Wi-Fi 访问。
网页遥控无独立账户登录，请只在受信任的局域网使用；没有为公网部署做验收。
