# RViz2 全屏性能与使用范围

2026-11-19，手机 Ubuntu22.04 / Mesa23.2.1 / Adreno540，电脑 Ubuntu26.10，2560×1440。所有 ROS 和 RViz2 运算仍在手机。

## 原因和修复

主要瓶颈在 GPU 图像读回、像素搬运及远程传输。加 `ssh -C` 或降低 JPEG 质量不能消除 GPU 读回成本。原生 2K 即使修正读回后仍约 6 FPS；这不满足流畅全屏。

原生 BGRA 带 alpha 的独立 1080p 读回测试约 9.18 Mpixels/s；使用进程专用适配库后约 36.75 Mpixels/s。适配库从 GPU 读取 RGBA，再通过 ARM NEON 在 CPU 内存中交换 R/B，向调用方仍返回 BGRA。60 组真实 FD540 像素比较全部一致，包含奇数宽度、4 种对齐、行长度和跳过参数；非零偏移 PBO 回退比较也通过。

适配库仅通过该 RViz 进程的 `VGL_GLLIB` 加载。没有替换系统 Mesa、桌面库或内核。关闭程序即结束影响。

流畅模式在手机渲染 1280×720，电脑按屏幕比例放大；当前屏幕正好 2 倍到 2560×1440。其他屏幕保持比例，必要时留边。鼠标位置由 GtkVnc 按比例映射。降低的是显示分辨率，雷达消息、地图分辨率、SLAM 配置均未降低。

## 测试解释

用户确认全屏“明显流畅，菜单和鼠标准确”。专用 framebuffer 与全屏窗口已分别核对为 1280×720 / 2560×1440。简单场景手机侧 VirtualGL 与 RViz 显示约 28–29 FPS；电脑交互片段约 27 次/秒更新后的重绘。静态画面无须持续发送，更新数下降不代表卡顿。

`rfb_update_rectangles_per_sec` 是 RFB 更新矩形数量，**不是 FPS**。`updated_client_paints_per_sec` 统计有新内容后的客户端绘制，也不能当作逐帧无丢失证明。不能仅凭 `VGL_FPS=30` 或 RViz 状态栏认定电脑实际收到 30 帧。

有地图及录制雷达/里程计回放时，手机侧约24–28 FPS；用户确认全屏地图也明显流畅。结果见上级 CHECK_RESULT.json。性能回放使用独立 ROS 域85，不发布运动命令；其显示用 map→odom 为常量，odom→base_link 来自录制里程计，laser_frame 静态外参来自现有 sensors.urdf，仅用于绘制负载，不能用于评估雷达贴合或定位精度。正式建图仍使用域0及原优化配置，不采用测试变换。

## 官方资料与取舍

- [VirtualGL advanced configuration](https://github.com/VirtualGL/virtualgl/blob/main/doc/advancedconfig.txt)：readback、JPEG、frame spoiling。交互时保留丢弃过时帧机制，避免积压。
- [TurboVNC performance](https://github.com/TurboVNC/turbovnc/blob/main/doc/performance.txt)：多线程编码与压缩开销、网络和客户端瓶颈；更高压缩等级未必更快。
- [TurboVNC H.264 discussion](https://github.com/TurboVNC/turbovnc/issues/19)：编码硬件与 GPU/CPU 间图像复制都会影响性能，H.264 不是无条件更快。

手机当前 `v4l2-ctl --list-devices` 只有 CAMSS 相机节点，没有可用 Venus 编码节点；FFmpeg 列出 h264_v4l2m2m 仅代表编译了接口，不能证明硬编码可用。本次未为了串流重编内核或引入未经验证的编码驱动。

默认采用低分辨率显示换流畅度；保留 rviz-direct 入口用于原 SSH+JPEG 方式。不能承诺原生2K或4K、60FPS与本机完全相同；网络往返和编码/解码延迟仍存在。

## 启动与停止

当前默认以 1280×720 窗口打开，按 F11 可手动切换全屏。上述全屏性能记录保留。

```bash
./phonecar.sh rviz 手机IP
# F11 切换全屏；Ctrl+Q 关闭
./phonecar.sh rviz-direct 手机IP  # 原窗口模式
```

显示组件保存在手机 `~/.local/lib/mi6-rviz/`，旧版备份在其 `before-*` 子目录；专用显示脚本是 `~/ws_carto/leap_live_mapping/remote-display.py`。`setup-rviz` 只更新这些组件。日志位于 `~/.local/state/mi6-rviz-remote/`。不改原 remote.rviz，窗口配置使用 session.rviz 副本。
