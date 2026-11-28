小米 6 · ORB-SLAM3 单目 VSLAM

已在手机原生编译安装，并完成标准数据集与小车相机实测。独立目录 ~/vslam；原内核、用户文件、遥控和 ~/ws_carto 保留。

1. 接入相机
手机、电脑和 ESP32-S3 相机连接同一个 2.4 GHz 热点。小米 6 的 AP 已按要求关闭并取消自启。
本次相机 Maturo_CAM_1CDBD49798B0，IP 10.15.179.170；视频为 http://10.15.179.170:81/，800×600 MJPEG。
IP 改变时，使用热点设备列表里的新地址。程序启动时核对相机身份。只让 camera_feed.py 连接原始视频流，其他窗口通过本地预览查看，避免争用相机。
已保存这只相机的实测标定：22 个有效视角，重投影 RMS 0.367 像素。不要套用 TUM 或手机 IMX386 的内参，也不要在 SLAM 输入前任意翻转、裁切、缩放图像。

2. 手机开始、查看、保存停止
  cd ~/vslam
  ./manage.sh start 10.15.179.170
  ./manage.sh status
  ./manage.sh save-stop

启动需先加载词袋，可能等待几十秒。之后先缓慢横向平移相机 10–20 厘米，保持看到同一片有文字、纹理和远近层次的场景；不要只原地转动或突然换掉整个视野。
手机预览：http://127.0.0.1:8767/ 。方向保持原样。
黄色点是初始化候选特征；绿色点是已跟踪地图点；state=2 表示正常跟踪，1 为等待初始化，3/4 为跟踪丢失。
程序不发送车辆运动指令。网页遥控前先确认小车已通电、USB 串口连接正常；本次相机实测使用手动平移。

每次 start 都创建新的一轮地图；不会自动继续上一轮。
结果在 ~/vslam/latest 指向的目录：atlas.osa（稀疏地图）、KeyFrameTrajectory.txt（优化后的关键帧轨迹）、poses.jsonl（在线逐帧状态）、slam.log。
不默认录视频或 rosbag。标定原始图片属于现场私人画面，保留在 runs/calibration-*，不要发布。

3. 电脑显示 RViz2
先在手机另开一个终端，保持下面的命令运行：
  cd ~/vslam
  ./manage.sh ros

然后在电脑运行（IP 换成手机当前地址）：
  cd ~/桌面/PhoneCar
  python3 scripts/mi6-rviz2-lowlatency.py 10.15.179.50 --scaled --config /home/sagit/vslam/vslam.rviz

默认窗口模式，F11 切换全屏；关闭 RViz 不会停止手机建图。结束后手机执行 save-stop，再在 ROS 输出终端按 Ctrl+C。
ROS 话题：/vslam/camera_pose、/vslam/path、/vslam/tracked_points；最后一个仅为当前视野内的点，不是完整全局点云。
坐标根为 vslam_map，相机为 vslam_camera_optical，初始方向遵循原始图像的相机光学坐标。

重要限制
这是单目稀疏建图，尺度为任意单位，不能直接当作米或小车 base_link 定位；尚未融合 IMU，也不生成 Cartographer 的二维占据栅格。
相机固件没有曝光时间戳，当前采用手机收到 JPEG 的单调时间。网络抖动、运动模糊和滚动快门会影响结果；本次未用外部真值评估小车定位精度。

2026-11-21 验证记录
- TUM fr1/xyz：完整 798 帧，784 帧跟踪；Sim(3) 对齐后的关键帧位置 ATE RMSE 0.00855 m，地图保存和读取通过。这不是实车厘米级精度承诺。
- 真实相机：1378 帧；初始化后连续跟踪 895 帧、约 119 秒，期间没有丢失；最多 352 个跟踪地图点，已保存 21 个关键帧和约 3.8 MB atlas。
- 实际 ROS 订阅收到位姿、路径、点云和 TF；用户确认看到绿色点和 RViz 轨迹。
- 已修复保存清理时的迭代器失效、空参考保护；关闭时等待工作线程。新增初始化匹配诊断和黄色候选点；采集端等待真正的新鲜帧，并使用跨进程重启仍递增的序号。

维护
手机选中源码：~/vslam/active-project -> src/ORB_SLAM3-clang，程序：~/vslam/bin/mi6_mono。
手机安装清单和哈希：~/vslam/installed.json；检查报告：~/vslam/logs/。
构建：Clang 14、C++14、ARMv8-A，脚本 ~/vslam/bin/build-clang-phone.sh，Pangolin 安装在 ~/vslam/local。
上游 ORB-SLAM3（GPLv3）：https://github.com/UZ-SLAMLab/ORB_SLAM3 ，commit 4452a3c4ab75b1cde34e5505a36ec3f9edcdc4c4。
Pangolin v0.6：https://github.com/stevenlovegrove/Pangolin ，commit dd801d244db3a8e27b7fe8020cd751404aa818fd。
本地源码归档：xiaomi6/checks/orbslam3-20261121/clang-source-validated.tar.gz；421 个源码文件已与手机实际内容逐一核对。
