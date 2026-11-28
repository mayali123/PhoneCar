小米 6 实时建图（2026-11-18）

计算、录包和 RViz2 均在手机上运行。电脑仅显示手机 GPU 渲染后的压缩窗口。
沿用 optimized-231814-final 的雷达 + IMU + 轮式里程计优化参数。
实时模式将 published_frame 改为 odom、provide_odom_frame 改为 false，
形成 map -> odom -> base_link -> {laser_frame, imu_link}，避免重复 TF。
2026-11-19 补充 use_pose_extrapolator=false：map->odom 使用扫描时刻的
tracking 位姿和同一时刻的 odom->tracking，不再混用 now 的外推位姿。
底盘 odom->base_link 的发布不变；内部 SLAM、IMU、里程计融合参数不变。
桥接 conversion.stamp 将所有传感器时间统一向下对齐 100 ns，单次变化
小于 100 ns，使原始 scan、odom TF 与 Cartographer 的时间精度一致。
这解决细微尾数造成的等待下一帧 TF；没有平移 0.25 秒，也没有虚构逐束时间。
手机补丁位于本目录 bridge-time-precision.patch；源文件在
~/leap_bridge_ws/src/leap_serial_bridge/leap_serial_bridge/conversion.py。
换环境移植时，在 ~/leap_bridge_ws 执行 patch --forward --batch -p1 < 补丁路径，
先备份原源码，再运行 test_bridge_time_precision.py 与原 bridge/control 测试。
手机串口服务需要在小车静止时重启以加载该 Python 文件。
未来新一轮 manage.sh start 自动使用修正后的 config.lua；历史 run/config.lua
和 bag 保持原样，不改成新参数冒充原始采集配置。
外参仍为上游名义安装参数，未实测标定。低频雷达建议缓慢行驶和转弯。

手机命令：
  cd ~/ws_carto/leap_live_mapping
  ./manage.sh start       启动新一轮建图，默认不录包
  ./manage.sh start --record  启动建图并录制 ROS 2 bag
  ./manage.sh status      查看运行状态
  ./manage.sh save-stop   完成轨迹、保存地图、停止并导出栅格地图

每轮输出到独立 runs/日期时间-随机后缀/，latest 指向最近一轮。
包含 config.lua、sensors.urdf 和 recording-enabled（0=不录包，1=录包）；
仅 --record 模式包含 bag/。两种模式执行 save-stop 后均保存
map.pbstream、map.pgm、map.yaml。默认模式仍保存地图及建图状态，不保存传感器原始数据。
参数只影响新启动的一轮；已在运行的建图与历史录包不受影响。
关闭 RViz2 窗口不会停止建图；结束时先松开遥控停车，再执行 save-stop。
本程序不发送运动指令、不替换串口服务、不自动开机启动。

电脑显示（从电脑图形终端运行，IP 按实际修改）：
  cd ~/桌面/xiaomi6
  python3 scripts/mi6-rviz2-lowlatency.py 10.15.179.32
手机上先用 manage.sh start 启动建图；显示脚本不会自行启动建图或运动。
关闭显示窗口只停止专用 RViz2 显示服务，建图继续运行；若开启录包也会继续。
最终地图仍须在手机上执行 manage.sh save-stop 保存。

实时车体位姿显示：Fixed Frame 保持 map，Car Pose (base_link) 坐标轴
通过现有 map->odom->base_link 跟随车体，不固定在地图原点。
红色 X 轴表示车头前向，绿色 Y 轴表示车体左侧，蓝色 Z 轴表示上方；
轴长 0.35 m 仅用于显示，不代表车体尺寸。没有增加 TF 或运动指令发布者。
该位姿是建图估计，仍受传感器、外参和闭环校正影响，不是真值。

回放刚才的一轮数据、测试显示（不移动小车，不运行实机建图）：
  python3 scripts/mi6-rviz2-lowlatency.py 10.15.179.32 --replay-test
测试使用隔离的 ROS_DOMAIN_ID=85，只读取 latest/bag 和已保存 map.pgm。
回放需要一轮已保存的 --record 数据；默认不录包的一轮不能用于录包回放。
回放读取配套 map.pbstream 的最终优化 tracking 位姿，将其与记录的
odom->base_link 和 base_link->imu_link 合成 map->odom 校正，再插值回放。
历史在线 map->odom 会被隔离，不再与最终地图混用；原始 /scan 的
时间戳、角度和距离不改动。轨迹节点之外保持最近校正，仍保留真实里程计。
保留完整优化四元数中的重力方向，不仅保留 yaw。
这用于最终地图的一致回放，不是独立真值精度证明，也不会改变实机域0。
雷达原始 time_increment=0；现有固件把一圈距离按角度重新整理后发送，
不提供每束采样时间。目前不能据此完成可靠的逐束运动去畸变，尤其
转弯时应缓慢移动，不能用 scan_time/360 猜出缺失的采样时序。
回放另需 pbstream_trajectory.py、replay_alignment.py 放在同一手机目录。

远程显示使用 VirtualGL EGL + Xvfb + x11vnc + TigerVNC：
  手机已安装 virtualgl 3.1.5、xvfb、x11vnc。
  专用显示 :91；VNC 5909 只监听手机环回地址，经 SSH 转发。
  电脑端仅解码画面，不安装或运行 ROS/RViz2；不共享手机桌面和剪贴板。
  电脑工作区 tools/rviz-remote/host 是当前 Ubuntu 26.10 x86_64 的免 sudo 查看器。
  换电脑请安装匹配该电脑系统的 tigervnc-viewer；不要跨发行版复制库。
  脚本优先使用本地查看器，无此文件则使用系统 vncviewer。
  当前工作区自动使用此前 USB 核验的 Mi6 SSH 身份；没有该私有身份文件的
  新电脑需先独立核实手机 SSH 指纹，不要关闭主机身份校验。
  手机程序文件 remote-display.py、remote.rviz、replay-display-test.py
  必须放在 ~/ws_carto/leap_live_mapping/，依赖手机 ROS Humble 与 ws_carto。
显示配置目标为 30 FPS、1024×720、TF 坐标轴关闭、激光队列 2、订阅深度 1。
30 FPS 是上限。2026-11-19 对照发现默认 PBO 取图回退造成开销，
改为 VGL_READBACK=sync；恢复默认 GPU 频率后短测手机端约 17 FPS，
旧模式约 9 FPS。该指标是 VirtualGL 渲染/取图吞吐，不等同电脑端显示帧率。
ssh -X -C + 手机 GPU 直接转发已核验 FD540，但短测约 3–5 FPS，
结果受当前无线网络影响，不承诺所有网络相同；详见 logs/leap-rviz-gpu-20261119/。
传感器、建图及录包频率没有降低。
手机日志：~/.local/state/mi6-rviz-remote/；停止显示：
  systemctl --user stop mi6-rviz-remote.service
不要改回旧的 LIBGL_ALWAYS_SOFTWARE=1 + SSH X11 转发来运行 3D。
详细测试数据在电脑 logs/leap-live-mapping-20261118/ 下。

设计参考：
  https://virtualgl.org/Documentation/Documentation
  https://tigervnc.org/doc/vncviewer.html

实时节点启动时发现原构建把 offline_node.cpp 编入公共共享库，造成重复
gflags 注册。修正 CMakeLists.txt，将它仅编入 cartographer_offline_node。
原安装及 CMake 文件备份在 backups/before-online-fix-*。
