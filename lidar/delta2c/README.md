# DELTA 2C LiDAR Toolkit

本组件位于 **PhoneCar 仓库的 `lidar/delta2c/`**，源码、测试和文档统一由 PhoneCar 的 Git 管理。
下文未特别说明时，命令在此组件目录执行；仓库根目录可使用 `./phonecar.sh lidar` 统一入口。

DELTA 2C PRO 二维旋转激光雷达的串口采集、协议解析与实时点云工具。支持 USB 转 TTL 直接连接 Linux 电脑，也支持 Ubuntu 手机接雷达、电脑通过 SSH 查看点云。首次调试不需要 ROS。

![无硬件模拟演示界面](docs/demo-viewer.png)

上图为**模拟演示**，不是硬件实测。实时查看器默认显示最新完整一圈，支持缩放、旋转、镜像、多圈叠加、暂停和截图；只有转速帧或数据中断时会明确显示状态。

## 功能

| 入口 | 用途 | 依赖 |
| --- | --- | --- |
| `tools/delta2c_capture.py` | 串口列举、定时被动采集、原始数据与时间日志 | Linux、Python 标准库、fuser |
| `tools/delta2c_analyze.py` | 离线解析、统计、CSV、报告和可选扫描图 | 标准库；绘图可选 matplotlib |
| `start_live_view.sh` | 本地串口、SSH 远程或无硬件演示的点云窗口 | PySide6；SSH 模式还需 OpenSSH |
| `tools/delta2c_live_stream.py` | 手机/电脑串口接收端，按完整一圈输出 NDJSON | Linux、标准库、fuser |
| `tools/delta2c_preflight.py` | USB、串口、驱动和权限只读检查 | Linux、标准库 |

已知协议版本 `0x11` / `0x13`，支持 `0xAE` 转速帧和 `0xAD` 测距帧，核验长度与累加校验和，保留原始距离与偏移字段。协议比例、角度方向和实际精度仍需结合实物核对。

## 安装与无硬件演示

接收端面向 Linux，建议 Python 3.10 或以上。本项目在 Python 3.10、Qt/PySide6 6.9.2 环境验证过查看器；手机端在 Ubuntu 22.04 / ARM64 验证过接收。未做 Windows/macOS 硬件验收。

Ubuntu/Debian 的电脑：

```bash
sudo apt install python3 python3-venv python3-pip psmisc openssh-client
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
bash start_live_view.sh --demo
```

模拟演示完全离线，不接触串口；窗口中有明确“无硬件数据”标识，移动圆形物体用于检查刷新、暂停与方向操作。尚未创建 `config.json` 时，直接运行启动脚本也默认进入演示。

只做采集、解析或测试时无需安装 requirements。只安装查看器可选 `requirements-viewer.txt`，只画离线扫描图可选 `requirements-plot.txt`。若机器已有合适的 Python/PySide6，可用 `DELTA2C_PYTHON=/path/to/python bash start_live_view.sh --demo` 指定解释器。

## 接线与接收约定

| 雷达端子 | 连接 |
| --- | --- |
| T | USB 转 TTL 的 RX |
| G | 雷达电源负极，与模块 GND 共地 |
| V | 雷达电子电路供电；同型号资料与本次历史测试使用 5 V |
| − / + | 独立电机电源负极 / 正极 |

电路供电与电机供电分别处理，不由本工具控制电源、GPIO 或 PWM。电机电压没有通用固定工作点；历史样机约 7.3 Hz 时有测距、约 9.4 Hz 时只报转速的现象只作为排查线索。

仅接收时模块 TX、DTR、RTS 不接雷达，并核对 RX 输入电平兼容性。软件不发送 UART 命令，但驱动在打开串口时仍可能改变握手线。采集前请断电接牢、核对公共地和电源，避免用小型串口板的电源引脚直接承担不明确的电机电流。详见 [接线与排查](docs/HARDWARE.md)。

复制现场状态模板：

```bash
cp physical_state.example.json physical_state.json
```

按实际情况填写；仅在接线确实满足时，将三个 `*_confirmed` / `*_disconnected` 字段改成 `true`。实时接收端会检查 `tx_to_rx_confirmed`、`common_ground_including_adapter`、`adapter_tx_dtr_rts_disconnected`，未知电压等项目继续写 `unknown`。该文件和运行日志已被 Git 忽略。

## 本地 USB 串口查看

```bash
python3 tools/delta2c_preflight.py
python3 tools/delta2c_capture.py --list
cp config.local.example.json config.json
bash start_live_view.sh --config config.json
```

`serial_port: "auto"` 只在系统恰有一个 USB 串口节点时选择该端口；没有或有多个候选会拒绝打开。多设备时，将配置改成实际稳定的 `/dev/serial/by-id/...` 路径。

## Ubuntu 手机接雷达，电脑远程查看

手机与电脑分别放置同一份 PhoneCar 项目源码，进入 `lidar/delta2c/`。手机只需 Python 3、psmisc（提供 fuser）和 openssh-server，无需安装 PySide6 或 matplotlib：

```bash
# 在手机的项目目录执行
python3 tools/delta2c_capture.py --list
cp physical_state.example.json physical_state.json
# 编辑 physical_state.json，按实际接线填写
```

电脑端：

```bash
cp config.example.json config.json
# 修改 host、user、remote_dir；需要时指定 serial_port
# 先使用实际用户名和手机地址登录，核对并保存 SSH 主机指纹
ssh YOUR_USERNAME@PHONE_ADDRESS
# 从手机退出后，在电脑项目目录执行
bash start_live_view.sh --config config.json
```

`remote_dir` 可以是手机绝对路径，也可以相对于远程用户主目录，默认 `PhoneCar/lidar/delta2c`；不使用 `~`。`physical_json`、`output_dir` 相对于接收端组件目录，SSH 模式下指手机上的文件和目录。`remote_python` 默认 `python3`。

启动器会复用 SSH 会话；需要密码时在终端输入，不把密码保存到项目中。默认核对系统 `known_hosts`，也可在本地配置中指定 `identity_file`、`known_hosts`、`host_key_alias`。配置示例没有设备序列号、真实 IP、私钥或固定电脑路径。

## 定时采集与离线分析

在串口所在的机器执行。真实采集与实时窗口不能同时占用同一串口，请先点窗口的“停止”。以下 `--wiring-confirmed` 表示你已经现场确认接线；输出目录必须尚不存在。

```bash
python3 tools/delta2c_capture.py \
  --port auto --baud 115200 --seconds 15 \
  --physical-json physical_state.json --wiring-confirmed \
  --out runs/first_capture
python3 tools/delta2c_analyze.py runs/first_capture/raw.bin
```

生成 `raw.bin`、`metadata.json`、`chunks.jsonl`、`summary.json`、`frames.csv`、`points.csv`、`report.md`。有可显示点且安装 matplotlib 时生成 `scan.png`。原始日志保留无法解析的字节，不裁剪 4 m 以上原始距离；metadata 保存原始文件 SHA-256、串口身份、带时区时间、系统和源码摘要。

无硬件也可以生成一份**明确标注为合成数据**的样例：

```bash
python3 examples/make_synthetic_capture.py --out runs/synthetic_example
python3 tools/delta2c_analyze.py runs/synthetic_example/raw.bin
```

## 查看器操作与记录

- 滚轮或“显示半径”缩放；“旋转”“左右镜像”用于核对现场方向。
- 默认最新一圈，也可叠加最近三圈/十圈；开头不完整圈不作为完整扫描显示。
- “暂停画面”只冻结显示，真实接收端继续保存；“停止”或关闭窗口会释放串口。
- 真实实时记录位于接收端 `runs/live_时间/`。窗口底部显示记录路径，电脑 `runs/latest_live_run.json` 和 `runs/live_view_status.json` 保存当前状态。
- 只有转速帧时显示等待测距；超过两秒没有新扫描时，旧点变灰并提示未更新。

使用纸板或墙面核对已知距离，再移动目标观察响应。转速正常、有字节、校验通过、有测距点、实际距离准确，是不同层次；本项目不会自动宣布通过物理精度验收。[协议说明](docs/PROTOCOL.md) 与 [历史验证范围](docs/VALIDATION.md) 记录了边界。

## 测试与上传 Git

```bash
python3 -m unittest discover -s tests -v
```

协议和 PTY 测试不访问实物；安装 PySide6 后还会运行离屏 GUI 演示与关闭测试。GitHub Actions 配置运行无硬件检查，尚未在你的远程仓库执行。

项目默认忽略虚拟环境、现场配置、SSH 身份、原始记录和压缩包。使用 **PhoneCar 顶层 Git** 提交，不在组件内再次初始化仓库。例如在 PhoneCar 根目录执行：

```bash
git add lidar/delta2c
git commit -m "Update DELTA 2C capture and point cloud viewer"
# 需要上传时，在检查远程地址后执行 git push
```

自动测试工作流位于 PhoneCar 的 `.github/workflows/delta2c-tests.yml`。组件尚未指定开源许可证，依赖和参考资料保留各自许可；不捆绑依赖二进制。组件 `SOURCE_MANIFEST.sha256` 校验组件源码，PhoneCar 顶层清单维护整个整理包的基线。
