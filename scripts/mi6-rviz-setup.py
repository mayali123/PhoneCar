#!/usr/bin/env python3
"""Install only user-local RViz display helpers; preserve all robot/SLAM data."""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('phone')
a = p.parse_args()
if a.phone.startswith('-') or not all(c.isalnum() or c in '.:-_' for c in a.phone):
    p.error('Invalid phone address')
base = Path(__file__).resolve().parent.parent
display_source = base / 'phone/leap_live_mapping/remote-display.py'
if not display_source.exists():
    display_source = base / 'scripts/leap-live-mapping/remote-display.py'
payload = json.dumps({'display': display_source.read_text(),
    'adapter': (base / 'scripts/mi6-rviz-fastread.c').read_text(),
    'controls': {str(f.relative_to(base / 'scripts/mi6-rviz-controls')): f.read_text()
                 for f in (base / 'scripts/mi6-rviz-controls').rglob('*') if f.is_file()}})
remote = r'''
import json,sys,subprocess,shutil,tempfile,os,time
from pathlib import Path
p=json.load(sys.stdin)
assert shutil.which('gcc'), '手机需先安装 gcc 和 libgl-dev'
base=Path.home()/'.local/lib/mi6-rviz';base.mkdir(parents=True,exist_ok=True)
target=Path.home()/'ws_carto/leap_live_mapping/remote-display.py'
assert target.parent.is_dir(), '手机未安装配套建图工作空间'
with tempfile.TemporaryDirectory(dir=base) as temp:
    d=Path(temp);src=d/'mi6-rviz-fastread.c';lib=d/'libmi6-rviz-fastread.so'
    src.write_text(p['adapter'])
    subprocess.run(['gcc','-shared','-fPIC','-O3','-Wall','-Wextra','-Wl,-Bsymbolic-functions','-Wl,--no-as-needed',str(src),'-o',str(lib),'-lGL','-ldl','-pthread'],check=True)
    compile(p['display'],str(target),'exec')
    # Build the optional view controller before installing the display update.
    controls=Path.home()/'mi6_rviz_controls'
    controls.mkdir(exist_ok=True)
    source=controls/'src/mi6_rviz_controls'
    backup=controls/('source-before-'+time.strftime('%Y%m%d-%H%M%S'))
    if source.exists():shutil.copytree(source,backup)
    for name,text in p['controls'].items():
        f=source/name;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(text)
    subprocess.run(['bash','-c','source /opt/ros/humble/setup.bash; colcon build --parallel-workers 1 --cmake-args -DCMAKE_BUILD_TYPE=Release'],cwd=controls,check=True)
    backup=base/('before-'+time.strftime('%Y%m%d-%H%M%S'));backup.mkdir()
    for old in (target,base/src.name,base/lib.name):
        if old.exists():shutil.copy2(old,backup/old.name)
    os.replace(src,base/src.name);os.replace(lib,base/lib.name)
    temporary=target.with_suffix('.py.new');temporary.write_text(p['display']);temporary.chmod(0o755);os.replace(temporary,target)
print('RViz 显示组件已安装；旧版保存在 '+str(backup))
'''
ssh = ['ssh', '-T', '-o', 'ConnectTimeout=10']
if os.getenv('MI6_SSH_BIND'):
    ssh += ['-b', os.environ['MI6_SSH_BIND']]
pin = os.getenv('MI6_SSH_KNOWN_HOSTS')
alias = os.getenv('MI6_SSH_HOST_KEY_ALIAS')
default_pin = base / 'secrets/ubuntu22-r6-flash-20261115-known-hosts'
if not pin and default_pin.exists():
    pin, alias = str(default_pin), alias or '172.16.42.1'
if pin:
    ssh += ['-o', 'StrictHostKeyChecking=yes', '-o', 'UserKnownHostsFile=' + pin]
if alias:
    ssh += ['-o', 'HostKeyAlias=' + alias]
ssh += ['sagit@' + a.phone, shlex.join(['python3', '-c', remote])]
raise SystemExit(subprocess.run(ssh, input=payload, text=True).returncode)
