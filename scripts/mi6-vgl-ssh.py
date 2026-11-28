#!/usr/bin/env python3
"""Own a loopback VGL client and an SSH X11/reverse-image tunnel as one session."""
import os
import ctypes
import ctypes.util
import fcntl
import hashlib
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time


def registered_client_port():
    """Read the VGL X property; it can survive a killed client (not a liveness check)."""
    x11 = ctypes.CDLL(ctypes.util.find_library('X11') or 'libX11.so.6')
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    x11.XDefaultRootWindow.restype = ctypes.c_ulong
    x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x11.XInternAtom.restype = ctypes.c_ulong
    x11.XGetWindowProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong,
        ctypes.c_ulong, ctypes.c_long, ctypes.c_long, ctypes.c_int, ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_int),
        ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
        ctypes.POINTER(ctypes.POINTER(ctypes.c_ubyte))]
    x11.XFree.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    display = x11.XOpenDisplay(None)
    if not display:
        raise RuntimeError('无法连接电脑 X 显示，请从电脑图形桌面终端运行。')
    prop = ctypes.POINTER(ctypes.c_ubyte)()
    try:
        atom = x11.XInternAtom(display, b'_VGLCLIENT_PORT', 1)
        if not atom:
            return None
        actual_type, count, remaining = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_ulong()
        actual_format = ctypes.c_int()
        status = x11.XGetWindowProperty(display, x11.XDefaultRootWindow(display),
            atom, 0, 1, 0, 19, ctypes.byref(actual_type), ctypes.byref(actual_format),
            ctypes.byref(count), ctypes.byref(remaining), ctypes.byref(prop))
        if status == 0 and actual_type.value == 19 and actual_format.value == 16 and count.value and prop:
            return ctypes.cast(prop, ctypes.POINTER(ctypes.c_ushort))[0] or None
        return None
    finally:
        if prop:
            x11.XFree(prop)
        x11.XCloseDisplay(display)


def listening_addresses(port):
    """Inspect local TCP listeners without sending invalid VGL protocol packets."""
    addresses = []
    for table in ('/proc/net/tcp', '/proc/net/tcp6'):
        path = Path(table)
        if not path.exists():
            continue
        for line in path.read_text().splitlines()[1:]:
            fields = line.split()
            if fields[3] == '0A' and int(fields[1].split(':')[1], 16) == port:
                addresses.append(fields[1])
    return addresses


def stop(proc):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def main():
    # Arguments are the already constructed SSH argv, ending in host, command.
    ssh = sys.argv[1:]
    if len(ssh) < 3 or ssh[0] != 'ssh':
        raise RuntimeError('请通过 mi6-rviz2-remote.sh --gpu-jpeg 启动。')
    root = Path(__file__).resolve().parent.parent
    client = root / 'tools/rviz-remote/vgl-client/opt/VirtualGL/bin/vglclient'
    if not client.is_file():
        raise RuntimeError('缺少随工作区附带的 VirtualGL 客户端。')
    compiler = shutil.which('cc')
    if compiler is None:
        raise RuntimeError('电脑需要 C 编译器（Ubuntu: sudo apt install gcc）。')
    state = Path(os.environ.get('XDG_STATE_HOME', Path.home()/'.local/state'))/'mi6-rviz-ssh'
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    display_key = hashlib.sha256(os.environ.get('DISPLAY', '').encode()).hexdigest()[:16]
    # A shared lock across both workspaces serializes clients on this X display.
    session_lock = (state / ('display-' + display_key + '.lock')).open('a')
    try:
        fcntl.flock(session_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        session_lock.close()
        raise RuntimeError('这个桌面已经有本工具启动的 RViz2 会话。请先关闭原 RViz2 窗口或在原终端按 Ctrl+C，再重新运行。')
    old_port = registered_client_port()
    if old_port and listening_addresses(old_port):
        session_lock.close()
        raise RuntimeError(f'当前桌面已有客户端正在监听端口 {old_port}；请先关闭原 RViz2 会话。本次没有终止已有客户端。')
    if old_port:
        print('检测到上次退出遗留的 VirtualGL 登记；已确认端口无人监听，本次将自动重建客户端。', flush=True)
    logpath = state / (time.strftime('%Y%m%d-%H%M%S') + f'-{os.getpid()}-client.log')
    client_proc = ssh_proc = None
    # Keep remote argv/environment intact; the preload belongs only to vglclient.
    with tempfile.TemporaryDirectory(prefix='mi6-vgl-') as tmp, logpath.open('w') as log:
        shim = Path(tmp)/'loopback.so'
        subprocess.run([compiler, '-shared', '-fPIC', '-O2', '-Wall', '-Wextra',
                        str(root/'scripts/vgl-loopback.c'), '-o', str(shim), '-ldl'], check=True)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = dict(os.environ, LD_PRELOAD=str(shim))
        if os.environ.get('MI6_VGL_PROFILE') == '1':
            env['VGL_PROFILE'] = '1'
        try:
            # -force bypasses VGL's stale-property-only check after our live-port
            # check and per-display lock. Each SSH session still uses an explicit port.
            client_proc = subprocess.Popen([str(client), '-force', '-port', str(port)],
                env=env, stdout=log, stderr=subprocess.STDOUT)
            # /proc verifies the bound address without an invalid VGL handshake.
            for _ in range(100):
                if client_proc.poll() is not None:
                    raise RuntimeError('VirtualGL 客户端启动失败：'+logpath.read_text())
                listeners = listening_addresses(port)
                if listeners:
                    if listeners != [f'0100007F:{port:04X}']:
                        raise RuntimeError('客户端未限制在本机回环地址，已停止。')
                    break
                time.sleep(.05)
            else:
                raise RuntimeError('VirtualGL 客户端启动超时。')
            remote = f'export VGL_CLIENT=127.0.0.1 VGL_PORT={port} __VGL_SSHTUNNEL=1; '+ssh[-1]
            command = ssh[:-2] + ['-o', 'ExitOnForwardFailure=yes',
                '-R', f'127.0.0.1:{port}:127.0.0.1:{port}', ssh[-2], remote]
            print(f'三维画面使用 JPEG，经 SSH 加密；本机客户端只监听 127.0.0.1。日志：{logpath}', flush=True)
            ssh_proc = subprocess.Popen(command)
            while ssh_proc.poll() is None:
                if client_proc.poll() is not None:
                    raise RuntimeError('画面接收进程已退出；已停止本次 SSH。日志：'+str(logpath))
                time.sleep(.2)
            return ssh_proc.returncode
        finally:
            stop(ssh_proc)
            stop(client_proc)
            session_lock.close()


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    signal.signal(signal.SIGHUP, lambda *_: sys.exit(129))
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
