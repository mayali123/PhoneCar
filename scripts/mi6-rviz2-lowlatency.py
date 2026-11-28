#!/usr/bin/env python3
"""RViz2 runs on Mi6 GPU; this PC only decodes the SSH-tunnelled VNC window."""
import argparse
import os
from pathlib import Path
import shlex
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import sys

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('phone', nargs='?', default='172.16.42.1')
p.add_argument('--bind', default=os.getenv('MI6_SSH_BIND'))
p.add_argument('--known-hosts', default=os.getenv('MI6_SSH_KNOWN_HOSTS'))
p.add_argument('--host-key-alias', default=os.getenv('MI6_SSH_HOST_KEY_ALIAS'))
p.add_argument('--user', default='sagit')
p.add_argument('--config', help='RViz config path on the phone')
p.add_argument('--port', type=int, default=15909, help='local loopback port')
p.add_argument('--attach', action='store_true', help='attach to an existing dedicated RViz session')
p.add_argument('--fullscreen', action='store_true', help='open the viewer full screen; F8 opens the menu to exit full screen')
p.add_argument('--domain', type=int, choices=(0, 85), default=0, help='0: live; 85: isolated display test')
p.add_argument('--scaled', action='store_true', help='client-side window scaling, fixed 1280x720 phone render')
p.add_argument('--replay-test', action='store_true', help='read-only paired saved bag replay in isolated domain 85')
p.add_argument('--replay-run', help='phone path to a paired map/bag/config run, only with --replay-test')
a = p.parse_args()
if a.replay_run and not a.replay_test:
    p.error("--replay-run requires --replay-test")
if a.phone.startswith('-') or not all(c.isalnum() or c in '.:-_' for c in a.phone):
    p.error('Invalid phone address')
if not os.getenv('DISPLAY'):
    p.error('Run from the PC graphical desktop')
base = Path(__file__).resolve().parent.parent
pin = base / 'secrets/ubuntu22-r6-flash-20261115-known-hosts'
if not a.known_hosts and pin.exists():
    a.known_hosts = str(pin)
    a.host_key_alias = a.host_key_alias or '172.16.42.1'
prefix = base / 'tools/rviz-remote/host'
viewer = prefix / 'usr/bin/xtigervncviewer'
env = dict(os.environ)
if a.scaled:
    probe = [sys.executable, '-c', "import runpy; runpy.run_path(" + repr(str(base / 'scripts/mi6-rviz-scaled-viewer.py')) + ", run_name='viewer_dependency_probe')"]
    if subprocess.run(probe, env=env, capture_output=True).returncode:
        gtk_prefix = base / 'tools/rviz-remote/gtk-vnc/usr/lib/x86_64-linux-gnu'
        env['GI_TYPELIB_PATH'] = str(gtk_prefix / 'girepository-1.0') + ':' + env.get('GI_TYPELIB_PATH', '')
        env['LD_LIBRARY_PATH'] = str(gtk_prefix) + ':' + env.get('LD_LIBRARY_PATH', '')
        if subprocess.run(probe, env=env, capture_output=True).returncode:
            p.error('请在电脑安装 python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-vnc-2.0；附带库适用于 Ubuntu 26.10 x86-64。')
elif viewer.exists():
    env['LD_LIBRARY_PATH'] = str(prefix / 'usr/lib/x86_64-linux-gnu') + ':' + env.get('LD_LIBRARY_PATH', '')
else:
    viewer = shutil.which('xtigervncviewer') or shutil.which('vncviewer')
    if not viewer:
        p.error('Install tigervnc-viewer on this PC')
ssh = ['ssh', '-T', '-o', 'Compression=no', '-o', 'ConnectTimeout=10',
       '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=3']
if a.bind:
    ssh += ['-b', a.bind]
if a.known_hosts:
    ssh += ['-o', 'StrictHostKeyChecking=yes', '-o', 'UserKnownHostsFile=' + a.known_hosts]
if a.host_key_alias:
    ssh += ['-o', 'HostKeyAlias=' + a.host_key_alias]
target = a.user + '@' + a.phone
started = False
replay_started = False
def interrupt(*_):
    raise KeyboardInterrupt
signal.signal(signal.SIGTERM, interrupt)
with tempfile.TemporaryDirectory(prefix='mi6-rviz-') as tmp:
    control = str(Path(tmp) / 'ssh')
    # Keep SSH attached to this terminal so it can read the phone password
    # from /dev/tty. setsid() detaches it and forces a graphical askpass helper.
    ssh_env = dict(os.environ)
    if os.isatty(0):
        ssh_env['SSH_ASKPASS_REQUIRE'] = 'never'
        print('正在连接手机；若提示密码，请输入手机用户 ' + a.user +
              ' 的登录密码（不是电脑 sudo 密码），输入时不显示字符。', flush=True)
    master = subprocess.Popen(ssh + ['-M', '-S', control, '-N', '-o', 'ExitOnForwardFailure=yes',
                              '-L', f'127.0.0.1:{a.port}:127.0.0.1:5909', target],
                              env=ssh_env)
    def remote(args, check=True):
        return subprocess.run(ssh + ['-S', control, target, shlex.join(args)], check=check)
    try:
        for _ in range(600):
            if master.poll() is not None:
                raise SystemExit('SSH 连接失败，RViz2 尚未启动。请检查上方提示及手机登录密码；无需使用 sudo。')
            if Path(control).exists():
                break
            time.sleep(.1)
        else:
            raise SystemExit('SSH 认证超时，请在电脑图形终端重新运行并输入手机登录密码。')
        if not a.attach:
            remote(['systemctl', '--user', 'stop', 'mi6-rviz-remote.service'], check=False)
            if a.replay_test:
                remote(['systemctl', '--user', 'stop', 'mi6-rviz-replay-test.service'], check=False)
                remote(['systemd-run', '--user', '--collect', '--unit=mi6-rviz-replay-test',
                        'bash', '-c', 'source /opt/ros/humble/setup.bash; export ROS_DOMAIN_ID=85 ROS_LOCALHOST_ONLY=1; exec ' + shlex.join(
                            ['python3', '/home/' + a.user + '/ws_carto/leap_live_mapping/replay-display-test.py'] +
                            (['--run', a.replay_run] if a.replay_run else []))])
                replay_started = True
            command = ['python3', '/home/' + a.user + '/ws_carto/leap_live_mapping/remote-display.py']
            if a.scaled:
                command += ['--size', '1280x720', '--fast-readback']
            if a.config:
                command += ['--config', a.config]
            if a.replay_test or a.domain == 85:
                command += ['--domain', '85', '--replay']
            setup = 'source /opt/ros/humble/setup.bash; source ~/ws_carto/install/setup.bash; exec ' + shlex.join(command)
            run = ['systemd-run', '--user', '--collect', '--unit=mi6-rviz-remote']
            if os.getenv('MI6_VGL_PROFILE') == '1':
                run += ['--setenv=MI6_VGL_PROFILE=1']
            remote(run + ['bash', '-c', setup])
            started = True
            time.sleep(4)
        print('RViz2 在手机 GPU 上运行；关闭此窗口只结束显示，不停止建图或遥控。', flush=True)
        if a.replay_test:
            print('当前是隔离域 85 的录包回放，不是实机数据，不会移动车辆。', flush=True)
        if not a.scaled:
            print('按 F8 打开查看器菜单，可切换全屏；远程画布保持 1024×720。', flush=True)
        view = [str(viewer), '-AutoSelect=0', '-PreferredEncoding=Tight',
                '-CompressLevel=2', '-QualityLevel=6', '-FullColor', '-RemoteResize=0',
                '-AcceptClipboard=0', '-SendClipboard=0', '-SendPrimary=0', '-SetPrimary=0',
                '-AlertOnFatalError=0', '-ReconnectOnError=0', '-Log', '*:stderr:30',
                '127.0.0.1::' + str(a.port)]
        if a.fullscreen:
            view.insert(1, '-FullScreen=1')
        if a.scaled:
            view = [sys.executable, str(base / 'scripts/mi6-rviz-scaled-viewer.py'), '--port', str(a.port)]
            if a.fullscreen:
                view += ['--fullscreen']
            if os.getenv('MI6_VGL_PROFILE') == '1':
                view += ['--stats']
            print('手机渲染 1280×720，电脑窗口按比例缩放；F11 切换全屏，Ctrl+Q 关闭。', flush=True)
        result = subprocess.run(view, env=env)
        if result.returncode:
            raise RuntimeError('Viewer failed. Phone logs: ~/.local/state/mi6-rviz-remote/')
    except KeyboardInterrupt:
        pass
    finally:
        if started:
            remote(['systemctl', '--user', 'stop', 'mi6-rviz-remote.service'], check=False)
        if replay_started:
            remote(['systemctl', '--user', 'stop', 'mi6-rviz-replay-test.service'], check=False)
        master.terminate()
        try:
            master.wait(timeout=4)
        except subprocess.TimeoutExpired:
            master.kill()
