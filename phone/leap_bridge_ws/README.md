# 小米 6 · LEAP 网页遥控与 ROS 2 串口桥

局域网浏览器 → WebSocket → `/cmd_vel` (`geometry_msgs/msg/Twist`) → 小米 6 单一串口节点 → 小车 MAVLink。手机 Ubuntu 22.04 / ROS 2 Humble；开发机 ROS 2 Jazzy。服务全部由手机提供，无外部 CDN、云端服务或公网转发。

## 手机使用

访问 `http://192.168.1.199:8080`（IP 变动后使用手机当前 IPv4 地址），无需密码。界面参照用户提供的遥控器图片，采用浅灰横屏背景、两侧圆形控制盘和蓝紫色滑块；左侧前后，右侧左右转向。页面固定横屏布局，竖屏视口自动旋转画布并转换触摸坐标；右上角按钮可切换进入/退出全屏，图标、标题和 aria-pressed 跟随浏览器真实状态；全屏时左上返回键优先退出全屏，不回退历史。系统返回键退出后可再次进入，退出时释放方向锁。兼容标准和 WebKit 前缀接口；方向锁不阻塞退出，异常全屏请求最多等待 2 秒，按钮恢复可用。不支持该 API 的浏览器使用旋转布局。横竖屏切换和进出全屏只将双杆归零，保留原有 WebSocket、session 和控制 lease，持续发送零速度；不用重新申请控制，新的动作需重新落指。全屏宿主短暂失焦按显示切换处理，不释放连接；真正隐藏/离开页面或网络超时仍执行停车保护。地址栏收放不退出控制，手指按住时冻结滑杆布局，松开后适配新尺寸。控制盘上移并扩大，前后在不超过约 18 CSS 像素、转向在约 23–35 CSS 像素的拖动内达到上限，末端有满量程区；允许从滑块边缘抓取，不会在落指时跳速。盘下显示目标速度。打开网页即自动连接，无需点击“启用”。右上原按钮位置改为“已连接/连接中/等待小车/仅查看”状态；小车暂未就绪时页面保持连接并等待，恢复后自动申请控制权。松手对应轴归零，底部“停止”清除双杆并立即停车，随后自动保持零速度就绪，新的动作需要重新落指。左上返回键先停车再返回。一个页面控制，其他页面只读等待，控制页面退出后，前台等待页可自动取得控制权；同一局域网页面的显式停止按钮也可停车。

```bash
~/leap_bridge_ws/tools/carctl status
~/leap_bridge_ws/tools/carctl logs
~/leap_bridge_ws/tools/carctl stop
~/leap_bridge_ws/tools/carctl start
~/leap_bridge_ws/tools/carctl restart
```

两个 systemd 服务 `leap-serial.service`、`leap-web.service` 以 sagit 用户开机启动。启动、重连和重启都保持零速度，前台网页自动重连并重新获取控制权，不沿用旧速度或旧触摸。日志在 journal。旧的 `manage_bridge.py start` 是只读接收模式，不要与系统服务同时启动。

## AP 无线路由直连

小米 6 发出 `Mi6-Car` 热点。另一台手机连接该热点后，在普通浏览器打开 **`http://192.168.6.1:8080`**，使用原有双滑杆；不需要外部路由器或互联网。连接提示“无互联网”时保留该 Wi-Fi 连接。网页仍然免登录，热点采用部署时指定的 Wi-Fi 密码，WPA 密码须为 8–63 位可打印 ASCII 字符。实际密码只保存在手机的 root 私有配置和 NetworkManager 密钥文件中，不写入源码模板。

魅族 20 Pro 的 AP 实测反馈：夸克可以打开该地址，微信内部浏览器打不开；应在夸克或普通浏览器地址栏直接输入上述 HTTP 地址。当前证据只能定位到访问方式的差异，不能据此断言微信的具体拦截机制，也不能把“临时关闭移动数据”的排查步骤视为必需条件。此前微信滑杆正常的反馈来自路由器局域网场景，与本次热点访问问题分开记录。

微信离线热点排查（2026-11-15）：用户确认同一微信能在原路由器 Wi-Fi 打开 `http://192.168.1.199:8080`；Mi6-Car 无外网时，关闭移动数据/飞行模式仅开 Wi-Fi、重新连接热点并重开微信仍失败，IP 和 `xiaomi-6.local` 两种地址都打不开。失败期间没有观察到控制手机对热点网页端口的 TCP 连接。临时给热点提供 DNS 转发和 IPv4 NAT 后，用户确认微信官网与遥控页均可打开；撤销转发并重新离线测试又失败。这证明联网条件会影响微信进入页面，尚未证明微信内部的具体拦截机制。用户要求最终完全离线可用，不能以借用路由器上网作为交付结果；继续定位需要魅族的网络状态和微信/WebView 实际错误，但用户已明确停止微信问题排查，离线微信兼容性保持未解决。临时转发已撤销，`ip_forward=0`，正式 AP 仍无互联网转发；诊断期间新增系统软件包 iptables、libip6tc2、libnftnl11、netbase。证据见 `evidence/wechat-ap-investigation-20261115.json`。

夸克全屏 Touch 输入修复已完成模拟回归，并部署到手机；实际夸克全屏拖动效果仍待用户确认。

```bash
~/leap_bridge_ws/tools/carctl ap status
~/leap_bridge_ws/tools/carctl ap on     # 开启，并设为开机启动
~/leap_bridge_ws/tools/carctl ap off    # 关闭，并取消开机启动
~/leap_bridge_ws/tools/carctl ap logs
```

`leap-ap.service` 管理独立虚拟接口 `mi6ap0`（父接口 `wlan0`）、AP 连接和 DHCP/DNS 进程，异常退出后重试。默认 2.4 GHz 频道 1，热点地址固定 `192.168.6.1/24`，客户端地址池 `192.168.6.10–192.168.6.100`。上网接口与热点共用一块射频；已验证当前频道 1 的路由器连接可以并行保留，其他信道组合需另行验证。热点本身无需上网连接，也不提供互联网转发。`carctl ap off` 只关闭热点；`carctl stop` 停止串口/网页服务而保留网络，方便维护。

手机部署路径：`/usr/local/sbin/leap-ap`、`/etc/systemd/system/leap-ap.service`、`/etc/leap-ap.json`（root:root，0600）。配置模板是 `deploy/leap-ap.example.json`，密码默认为空，须部署时填写。修改手机配置后执行 `sudo /usr/local/sbin/leap-ap check` 和 `sudo systemctl restart leap-ap.service`。服务只管理自己的 `leap-ap` 配置和 `mi6ap0` 接口，不改原路由器连接文件；停用时删除虚拟接口。原网络设置已私下备份在手机 `~/leap-backups/ap-before-20261115/`，不要把含凭据的备份加入公开源码。

本机 HTTP 成功和 Wi-Fi 扫描只能证明服务及广播存在；跨设备 DHCP、HTTP、WebSocket 和脱离路由器后的验证结果分别保存在 `evidence/ap-client-20261115.json`、`evidence/ap-offline-client-20261115.json`。实测时浏览器禁止发送控制指令，不以页面可打开代替小车串口或运动验收。

## USB 集线器供电

新集线器使用自带的 USB-C 上行插头直插小米 6，小车使用 USB-A 转 C **数据线**连接集线器的 USB-A 口。手机当前定制驱动 `mi6_pmi8998_extcon` 支持 USB 主机模式，但默认关闭 OTG 供电；自带电源的小车直连能工作，并不代表集线器也能在无供电时工作。

2026-11-15 实机检查发现 `host=1 boost=0 vbus_allowed=0`。临时开启该驱动供电后，识别到 `05e3:0610 USB2.1 Hub`，实测 VBUS 约 5.06 V、`fault=0`。驱动按硬件 CC 状态允许供电，限流 500 mA，已有外部电压时不主动开启升压。持久配置模板为 `deploy/mi6-usb-otg.conf`，应安装到 `/etc/modprobe.d/mi6-usb-otg.conf`；不适用于其他手机或驱动。此项不改变充电协议配置。

已在手机安装该配置，`modprobe --show-depends` 确认加载参数为 `vbus=1`；拔插后自动恢复供电并重新识别集线器，未执行手机重启测试。原设置备份在 `~/leap-backups/usb-hub-before-20261115-1659/`。小车改接另一个 USB-A 口后，设备出现在 `1-1.2`（`1a86:7522`），CH341 驱动创建 `/dev/ttyUSB0`，原串口服务自动恢复。18 秒只读遥测验证覆盖全部 9 个话题，IMU/里程计约 50 Hz；诊断观察区间内新增 4546 个有效帧，CRC 错误、丢弃字节、重连计数均无增长。本次未发送运动命令。雷达仍有不完整扫描丢弃（观察区间新增 36 次），因此此结果证明串口通信恢复，不代表雷达数据无丢帧。证据见 `evidence/phone-usb-hub-20261115.json` 和 `evidence/phone-hub-telemetry-20261115.json`。

只出现集线器或 `USB 2.0 BILLBOARD` 不代表小车串口已连通；还需出现 `1a86` 串口设备、`/dev/ttyUSB0` 及 ROS 实时遥测。供电不足时需要支持正确电源隔离的外部供电集线器；小车本身保持正常供电。检查命令：

```bash
cat /sys/bus/platform/devices/800f000.spmi:pmic@2:usb-extcon@1300/status
ls -l /dev/serial/by-id/
~/leap_bridge_ws/tools/carctl status
```

## 配置与接口

修改 `config/robot.yaml` 后重启服务。默认线速度上限 0.15 m/s，角速度上限 0.6 rad/s；配置共享给网页和串口节点。`linear.x > 0` 为前进，`angular.z > 0` 为左转，其余 Twist 分量须为零。帧内单位为 m/s、rad/s，固件自行换算 mm/s，编码中不再重复转换。

- HTTP：`GET /` 静态界面；`GET /api/state` 状态，link 字段提供连接/关闭/有效指令/拒绝计数及最后拒绝原因，便于区分控制超时与连接断开。按用户要求不设登录或密码。
- WebSocket：`GET /ws`，要求同源 Origin。服务器 hello 提供连接 session，状态以 10 Hz 提供短期 challenge；客户端 acquire 获得 lease，以 20 Hz 发送 velocity；stop 全局停车并撤销控制，release 仅释放当前连接自己的控制权。每条消息必须包含 session、严格递增 seq；acquire/velocity 还需有效 challenge，velocity 包含 lease、linear、angular。标记有效期 750 ms（涵盖网络往返延迟），操作指令接收间隔仍独立限制为 300 ms。浏览器接收状态的容忍间隔为 500 ms，超过 2 秒没有状态则重建连接；旁观页面的离焦、后台等事件不发送全局停车，显式停止按钮仍可停车。自动申请控制权后可等待最多 1 秒完成零速度握手，第一条有效速度指令之后立即按 300 ms 操作间隔停车。状态携带 ack_seq，申请前排队的旧状态不能撤销刚取得的控制权。每次重连获取新 lease/generation，并清空双杆和指针捕获；迟到的握手回包不能恢复旧触摸。
- 限制 WebSocket 大小、连接数和消息频率。服务拒绝非私网 IPv4 来源、不匹配的 Origin 和任意域名 Host，接受私网 IP、localhost、xiaomi-6.local；同一局域网内无需凭据即可访问。
- 串口节点订阅 `/cmd_vel`，reliable/volatile/depth=1。新增 `/leap/control_status` (`std_msgs/msg/String`) 10 Hz，包含连接、控制就绪、进程/连接代号和限幅后的指令。原有传感器话题保留。
- systemd 默认 `ROS_LOCALHOST_ONLY=1`、`ROS_DOMAIN_ID=0`，ROS 控制通道仅在小米 6 本机通信；局域网遥控走 HTTP/WebSocket。未来需要外部 ROS 导航时，应单独设计命令仲裁和网络配置，不能直接并发向 `/cmd_vel` 发布。

## 停车机制与限制

网页离焦、切后台、触摸取消/松手、返回或主动停止会发送零速度。自动连接握手阶段保持零速度，最多等待 1 秒；收到第一条速度指令后，服务器收到指令间隔超过 300 ms，或状态变旧/串口连接代号变化，会停止并撤销控制权。串口节点超过 500 ms 未收到 `/cmd_vel`，或有效里程计超过 500 ms 未更新，持续发送零速度。检查周期 50 ms，实际响应包含调度和传输延迟，不是硬实时保证。速度值必须为有限数字，前后两级独立限幅；停止不做减速延迟。

串口以 230400 8N1 独占读写，持续接收遥测；发送最多保留一个部分帧和一个可替换的最新帧，保证帧不交错。写阻塞超过 100 ms 会断开并清除命令。重连至少 500 ms 内保持零速，等待新遥测和网页重新取得控制。正常服务退出尽力发送零速度并恢复 termios。

**本期不改固件。USB 拔掉、手机死机、串口进程强制终止或控制板无响应时，手机无法保证小车停车；网页停止不是硬件急停。** 原厂手柄、其他 MCU 控制入口也可能覆盖串口命令。实车首次验收须先架空车轮，确认控制源、前后与左右方向，再做低速地面测试。

当前 MAVLink 字段解释针对固定上游提交 `806d2fa02de9085c8ef413f59dc9e421c88d51f5`。消息 84 使用 type_mask=1511，仅 vx/vy/yaw_rate 有效，vy=0。该固件忽略 coordinate_frame 并直接使用原生 ROS/FLU 数值，不能按通用 NED 标签翻转符号，也不能直接套用到飞控固件。

## 部署与恢复

网页节点用独立线程的阻塞 ROS executor 接收遥测，避免在 HTTP 事件循环中频繁空轮询。

手机当前 Wi-Fi 连接 `instellar` 已设置 `802-11-wireless.powersave=2` 并实时关闭无线省电；连接配置会持久生效。旧值保存在 `~/leap-backups/wifi-powersave-before-optimization.txt`。内核日志确认两个同名接入点之间漫游时发生密钥安装超时，因此当前连接还固定 BSSID 为 `84:15:D3:43:DE:28`，避免自动漫游与后台扫描。该设置针对当前活动区域；更换路由器或需要跨接入点移动时，用 `sudo nmcli connection modify instellar 802-11-wireless.bssid ""` 取消固定并重新连接。旧 BSSID 值保存在 `~/leap-backups/wifi-bssid-before-optimization.txt`。网络本身发生长时间停顿仍会触发停车，页面显示实际原因。

源码以 Python 直接运行，不依赖 Cartographer，也无需编译 C++。依赖 ROS 2 Humble 的现有消息包和 `python3-aiohttp`。`tools/run_service.sh serial|web` 加载 ROS 环境并运行对应模块。ROS 包仍支持 colcon 安装。

服务模板在 `deploy/`，指定 `/home/sagit/leap_bridge_ws`。网页服务不再读取旧口令文件。备份放在手机 `~/leap-backups/`，部署前完整保存原工作空间（包含已有日志/运行文件）。回退时先停止两个服务，恢复备份的源码；确认回到只读接收模式后再按旧工具启动。不要从旧 run PID 文件杀进程。

## 验证

本地先加载 ROS 环境，将两个 src 包目录加入 PYTHONPATH。测试依赖 pytest、pytest-asyncio、aiohttp；浏览器验证使用 Playwright 与本机 Chrome。

```bash
source /opt/ros/jazzy/setup.bash
export PYTHONPATH="$PWD/src/leap_serial_bridge:$PWD/src/leap_web_control:$PYTHONPATH"
python3 -m pytest src/leap_serial_bridge/test src/leap_web_control/test -q
ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=84 python3 tools/test_teleop_pty.py
```

`tools/test_teleop_pty.py` 使用临时 PTY 模拟 MCU，运行真实 ROS 节点；覆盖网页→ROS→MAVLink、断网、300 ms 操作超时、遥测过期、USB 重连、网页进程被终止及重启不恢复运动。`--serve` 可启动隔离模拟环境供浏览器测试，模拟页面同样无需密码。任何测试都不打开实体串口。

实际测试结果在 `evidence/`。实车未连接时，只能验收软件和模拟链路，不能据此声称物理运动方向或真实刹停已验证。

拖动和延迟自测（与上面的模拟服务使用同一隔离 ROS_DOMAIN_ID，依次执行，勿并发争抢控制）：

```bash
# 一个终端保持模拟串口与网页服务
ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=84 python3 tools/test_teleop_pty.py --serve --port 18877
# 另一个终端依次执行；所有指令仅进入模拟串口
python3 tools/test_web_browser.py
python3 tools/test_web_drag.py
python3 tools/test_web_latency.py
python3 tools/test_web_latency.py --browser
```

拖动测试覆盖六种横竖屏尺寸、从中间与偏心落指开始的双向满量程、滑出控制盘后的捕获、30 秒持续满速及松手归零。延迟代理保持消息顺序，以双向各 180 ms 延迟、每侧偶发 80 ms 抖动验证真实浏览器。此前在 360 ms 往返下旧版完全不能开始运动，基线保存在 `evidence/latency-baseline.json`。

### 浏览器长按与系统手势

2026-11-15 夸克全屏前后杆中途停住的修复：`tools/test_web_fullscreen_touch.py` 在隔离模拟服务中进入真实 Chromium 全屏，主动截断触屏 Pointer 移动事件，验证 Touch 移动仍达到正反满量程，并覆盖缩放、双指独立松手、移出控制盘、触摸取消、鼠标回归和会话保持。修改前该场景不能达到满量程，修改后通过；这是事件处理回归测试，不代表已经在夸克或 Flyme 上实测，也不能据此确定系统手势的具体来源。结果见 `evidence/web-fullscreen-touch.json`。

遥控盘以 `touch-action:none` 配合非 passive 的 `touchstart`/`touchmove` 监听，在触摸开始时取消浏览器默认手势；控制界面还拦截 contextmenu、selectstart、dragstart、Safari gesture 事件，并关闭选择、callout、原生拖拽。手指速度直接由 Touch Events 坐标更新，不依赖全屏浏览器可能中断的兼容 Pointer 移动事件；document 捕获阶段跟踪各自的触摸编号，移出控制盘仍能拖动，单独松手只清零对应轴。鼠标和触控笔继续使用 Pointer Events 及指针捕获。坐标根据控制盘实际缩放换算；前后杆满量程的输入距离上限为 18 CSS 像素（20 像素行程乘以 0.9 满量程阈值），速度上限仍为 ±0.15 m/s。普通按钮仍可触摸点击，真正的 touchcancel，以及鼠标/触控笔的 pointercancel 仍立即归零。停止、全屏切换或连接重建均清空触摸编号，旧手指移动不能恢复运动。

魅族 20 Pro 的屏幕压感 mBack、Flyme 导航/Aicy 等是系统层功能，网页不能彻底屏蔽；不能只凭震动确定触发了哪一项。优先点击右上全屏、启用系统自动旋转后横持，避开底边。控制手机为魅族 20 Pro，用户已确认微信内浏览器的滑杆正常，夸克曾出现震动和触摸中断；仅凭震动不能判断是夸克原生手势还是 Flyme。在更新页面后，可用同一地址在 Chrome 作对比：只有夸克复现则优先检查浏览器手势；两者都复现再检查系统导航。不要依赖未经核实的夸克设置菜单路径。若仍有系统触发，可在设置搜索 mBack/导航方式/Aicy，暂时关闭对应手势作对比，不要只关闭震动掩盖触摸取消。

`python3 tools/test_web_touch_gestures.py` 在隔离模拟服务上验证横/竖屏长按 1.4 秒后拖动、双指长按移动、默认手势取消、按钮触摸点击，以及真实触摸取消归零。桌面浏览器触摸模拟无法验证 Flyme 的系统振动或导航拦截，需由实际控制手机确认。

`python3 tools/test_web_fullscreen.py` 验证真实 Chromium Fullscreen API 的反复进出、用 exitFullscreen 模拟系统退出后再进入、网页返回优先退出全屏、全屏变化归零但保持同一连接与控制权、方向锁挂起不阻塞退出、原生请求无响应后恢复，以及 WebKit 前缀接口契约。微信宿主的物理返回键行为仍需实机确认，不能将桌面测试当作微信实测。

## 自动连接自测

前台页面在服务器、小车遥测就绪且无人控制时自动申请控制权；断网约 700 ms 后开始重试，服务器未启动时持续尝试，状态恢复、USB 重连或服务重启后自动取得新的零速度控制权。接收状态停滞超过 500 ms 则停车，超过 2 秒重建连接。普通失焦/隐藏时释放本连接的控制权（全屏切换引起的短暂失焦除外），重新回到前台自动恢复；后台页面不会自动抢占。显式停止后自动恢复零速度就绪，旧手指继续移动无效，需重新落指（touchstart 或鼠标/触控笔 pointerdown）。不会自动恢复断开前的运动。

`ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=87 python3 tools/test_web_auto_connect.py` 自行创建独立 PTY 和真实 ROS 网页/串口节点，覆盖打开即连接、等待小车上线、真实浏览器离线/在线、套接字关闭、遥测中断、USB 重连、网页服务被终止与重启、停止后不重放旧触摸、失焦/回前台、状态超时恢复、多页面仲裁和自动接管。所有非零命令仅进入模拟串口。
