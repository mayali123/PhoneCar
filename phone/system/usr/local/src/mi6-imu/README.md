# 小米 6 IMU

针对当前最终开发内核 `6.0.0-mi6-suspend1`（build ID `3de9156284a1ca09f2cedb4b71c8e0a6d50d018f`）。通过原有 SLPI/SMGR 接入实际 ICM20690；普通 raw IIO 接口不要求重编译内核、MSM/GPU 或开启 IIO buffer。

- `mi6-imu`：显示实际加速度（m/s²）、角速度（rad/s）；`mi6-imu --watch` 持续显示，`--json` 输出数据。
- `mi6-imu-monitor.py`：手机图形程序“小米 6 IMU”，实时显示六轴数值、最近 15 秒曲线和实际读取频率，不保存采样文件。安装需要 `python3-gi`、`python3-gi-cairo`、`gir1.2-gtk-3.0`。
- 原生 Wayland 会话：Xorg 改变横竖屏桌面尺寸时会关闭面板。实机 Xorg 切换约 0.5 秒、出现背光关闭；Wayland 的同类操作约 0.03 秒且背光不关闭，用户已确认无黑屏、方向及触摸正常。原 Xorg 配置保留，可从登录界面回退。
- `iio-sensor-proxy`：Ubuntu 标准 D-Bus 传感器接口；安装方向通过 `61-mi6-imu.rules` 校正。GNOME 的旋转锁仍按原桌面机制控制。
- `driver/`：GPL-2.0-only 内核模块和来源保留的 SMGR 协议定义。修正 Linux 6.0 QMI 事务返回值/查找匹配、u32 host 长度、请求/样本格式；挂起及卸载时停止采样，忽略无效样本。
- `registry/`：GPL-3.0-or-later sns-reg 及修正，来源见 `SOURCE.json`。通过原机 registry 读取真实配置；写回只在内存，不写 persist。原机 RGB NV 组缺失会让整个 SMGR 初始化等待，即使仅使用加速度计/陀螺仪，也须提供该组。

工作区构建模块：`python3 scripts/build-mi6-imu.py`。依赖现有经过核验的最终内核源码、构建目录与 rootless toolchain，拒绝不匹配的配置和 Module.symvers。产物在 `artifacts/ubuntu22-sagit-imu/`。编译与导入 CRC 通过不等于实机测试通过；具体验收见工作区 `MI6_IMU_BRINGUP.md`。

手机上以 root 运行 `install.sh` 前，将配套 `mi6-smgr.ko` 和 `BUILD.json` 放在本目录，安装 `gcc`、`libqrtr-dev`、`e2fsprogs`、`iio-sensor-proxy`。脚本校验实际内核 build ID 和模块校验和，然后编译注册表服务、安装配套源代码、单位和模块。`--no-start` 仅安装文件；`--wayland` 额外配置已验收的 Wayland 会话，不自动中断当前会话。不要与临时测试注册表服务同时运行。

首次启动 `prepare-registry.py` 只读提取本机 persist 中 `/sensors/sns.reg` 到 `/var/lib/mi6-imu/registry.bin`，权限 0600；之后保持该文件。不会写原分区。若原机文件不存在/不完整则失败，不伪造校准数据。

公开包不得包含开发手机的原始 persist、`registry.bin`、secrets 或含原机校准值的测试文件。公开副本清理该私有文件后，在目标手机首次启动时从目标手机自己的 persist 只读生成。私有离线快照仍完整保留全部实机文件；参照 `MI6_RELEASE_PRESERVATION_POLICY.md`。

## IMU 观察与后续 VSLAM

安装后从应用列表打开“小米 6 IMU”，或运行：

```sh
mi6-imu-monitor
```

按用户要求仅实时查看，不提供 CSV、录制按钮或采样文件输出。最多 600 组样本保存在内存，关闭程序后释放；程序打开时阻止自动熄屏，仍允许手动挂起。

数值使用原始 SMGR 坐标，不套用显示自动旋转矩阵。曲线内部时间使用手机 Linux `CLOCK_MONOTONIC`，不是传感器硬件采样时间；轴与传感器分开读 sysfs，缓存可能重复，不能将一次读取视为同一时刻的六轴采样包。

当前驱动报告与程序读取均以 20 Hz 为上限；图中频率是用户态读取频率。该程序用于看数据、检查安装与运动响应，**不是已完成同步的 VSLAM 数据采集器**。后续视觉惯性融合需要更高频率的可靠 IMU 数据流、原始采样时间戳与相机帧/曝光时间对齐，以及相机内参、畸变、IMU 噪声/偏置和相机—IMU 外参标定。相机预览及自动旋转正常不能替代这些验证。
