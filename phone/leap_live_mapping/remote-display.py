#!/usr/bin/env python3
"""Dedicated phone-side GPU RViz display. No robot commands or desktop sharing."""
import argparse
import os
from pathlib import Path
import secrets
import signal
import subprocess
import time
import re

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--config', default=str(Path.home() / 'ws_carto/leap_live_mapping/remote.rviz'))
p.add_argument('--domain', type=int, default=0)
p.add_argument('--replay', action='store_true')
p.add_argument('--size', default='1024x720', help='dedicated framebuffer, e.g. 1280x720')
p.add_argument('--fast-readback', action='store_true')
p.add_argument('--original-drag', action='store_true', help='use the original RViz map drag direction')
a = p.parse_args()
if not re.fullmatch(r'\d{3,4}x\d{3,4}', a.size):
    p.error('Invalid framebuffer size')
width, height = map(int, a.size.split('x'))
if not (640 <= width <= 2560 and 480 <= height <= 1440):
    p.error('Framebuffer size out of range')
state = Path.home() / '.local/state/mi6-rviz-remote'
state.mkdir(parents=True, exist_ok=True, mode=0o700)
os.chmod(state, 0o700)
os.umask(0o077)
children = []
logs = []

def stop(*_):
    raise SystemExit(0)

for sig in (signal.SIGTERM, signal.SIGINT):
    signal.signal(sig, stop)

def start(name, args, env):
    f = (state / (name + '.log')).open('w')
    logs.append(f)
    child = subprocess.Popen(args, env=env, stdout=f, stderr=subprocess.STDOUT)
    children.append(child)
    return child

env = dict(os.environ, DISPLAY=':91', XAUTHORITY=str(state / 'Xauthority'),
           QT_QPA_PLATFORM='xcb', QT_AUTO_SCREEN_SCALE_FACTOR='0', QT_SCALE_FACTOR='1',
           ROS_DOMAIN_ID=str(a.domain), ROS_LOCALHOST_ONLY='1',
           VGL_DISPLAY='egl0', VGL_COMPRESS='proxy', VGL_SPOIL='1', VGL_FPS='30',
           VGL_READBACK='sync',
           VGL_PROFILE=os.getenv('MI6_VGL_PROFILE', '0'), VGL_LOG=str(state / 'virtualgl.log'),
           vblank_mode='0', XDG_RUNTIME_DIR='/run/user/' + str(os.getuid()))
for key in ('LIBGL_ALWAYS_SOFTWARE', 'LIBGL_ALWAYS_INDIRECT', 'WAYLAND_DISPLAY',
            'QT_PLUGIN_PATH', 'QT_QPA_PLATFORM_PLUGIN_PATH'):
    env.pop(key, None)
if a.fast_readback:
    library = Path.home() / '.local/lib/mi6-rviz/libmi6-rviz-fastread.so'
    if not library.is_file():
        raise SystemExit('Missing fast-readback library: ' + str(library))
    env.update(MI6_RVIZ_FAST_READBACK='1', VGL_FORCEALPHA='1', VGL_GLLIB=str(library))
try:
    # A fixed display/port is intentional: refuse conflicts rather than take over
    # another application or expose the phone desktop.
    if Path('/tmp/.X11-unix/X91').exists():
        raise RuntimeError('Display :91 is already in use')
    (state / 'Xauthority').touch(mode=0o600)
    subprocess.run(['xauth', '-f', env['XAUTHORITY'], 'add', ':91', '.', secrets.token_hex(16)], check=True)
    x = start('xvfb', ['Xvfb', ':91', '-screen', '0', a.size + 'x24',
                       '-nolisten', 'tcp', '-auth', env['XAUTHORITY']], env)
    for _ in range(100):
        if x.poll() is not None:
            raise RuntimeError('Xvfb failed; see xvfb.log')
        if subprocess.run(['xdpyinfo'], env=env, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0:
            break
        time.sleep(.1)
    else:
        raise RuntimeError('Xvfb startup timed out')
    gpu = subprocess.run(['/opt/VirtualGL/bin/vglrun', '-d', 'egl0', '-c', 'proxy',
                          'glxinfo', '-B'], env=env, capture_output=True, text=True)
    (state / 'gpu.txt').write_text(gpu.stdout + gpu.stderr)
    if gpu.returncode or 'FD540' not in gpu.stdout:
        raise RuntimeError('Adreno GPU verification failed; see gpu.txt')
    # Loopback only; accessed through authenticated SSH. Clipboard is disabled.
    start('vnc', ['x11vnc', '-display', ':91', '-auth', env['XAUTHORITY'],
                  '-desktop', ('Mi6 RViz2 - RECORDED BAG (domain 85)' if a.replay
                               else 'Mi6 RViz2 - LIVE (domain ' + str(a.domain) + ')'),
                  '-localhost', '-listen', '127.0.0.1', '-rfbport', '5909',
                  '-nopw', '-forever', '-shared', '-noxdamage', '-nowf',
                  '-noxrecord', '-nosel', '-wait', '10', '-defer', '5',
                  '-pointer_mode', '2', '-input_skip', '1', '-nowait_bog', '-setdefer', '-1'], env)
    ros_args = ['--ros-args', '-p', 'use_sim_time:=' + ('true' if a.replay else 'false')]
    # Session copy only: preserve the user's config and SLAM parameters.
    import yaml
    config = yaml.safe_load(Path(a.config).read_text())
    # Keep coordinates, TF and saved user config unchanged; only alter the view
    # controller's mouse deltas. The user-local plugin is optional for old setups.
    controls = Path.home() / 'mi6_rviz_controls/install/mi6_rviz_controls'
    reverse_drag = False
    if controls.is_dir() and not a.original_drag:
        prefix = str(controls)
        env['AMENT_PREFIX_PATH'] = prefix + ':' + env.get('AMENT_PREFIX_PATH', '')
        env['LD_LIBRARY_PATH'] = str(controls / 'lib') + ':' + env.get('LD_LIBRARY_PATH', '')
        current = config.get('Visualization Manager', {}).get('Views', {}).get('Current', {})
        if current.get('Class') in ('rviz_default_plugins/TopDownOrtho', 'mi6_rviz_controls/ReverseOrtho'):
            current['Class'] = 'mi6_rviz_controls/ReverseOrtho'
            current['Screen Space Rotation'] = True
            reverse_drag = True
    geometry = config.setdefault('Window Geometry', {})
    geometry.update(Width=width, Height=height, X=0, Y=0, QMainWindowState='')
    session_config = state / 'session.rviz'
    session_config.write_text(yaml.safe_dump(config, sort_keys=False))
    start('rviz', ['/opt/VirtualGL/bin/vglrun', '-d', 'egl0', '-c', 'proxy',
                   'rviz2', '-d', str(session_config)] + ros_args, env)
    (state / 'session.txt').write_text(f'domain={a.domain}\nreplay={a.replay}\nconfig={a.config}\nsize={a.size}\nfast_readback={a.fast_readback}\nreverse_drag={reverse_drag}\n')
    while True:
        time.sleep(.5)
        for child in children:
            if child.poll() is not None:
                raise SystemExit(child.returncode)
finally:
    for child in reversed(children):
        if child.poll() is None:
            child.terminate()
    for child in reversed(children):
        try:
            child.wait(timeout=4)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
    for f in logs:
        f.close()
