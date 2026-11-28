#!/usr/bin/env python3
"""Read-only application inventory on Xiaomi Mi6; emits no file contents/credentials.

This inventories software, not a filesystem-consistent full phone backup. No
robot commands, service changes, kernel changes or network changes are issued.
"""
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

SKIP = {'.git', '__pycache__', '.pytest_cache', 'build', 'install', 'log', 'logs',
        'runs', 'run', 'backups', '.cache', '.venv', 'venv', 'node_modules'}
RELEVANT = re.compile(r'leap|carto|rviz|vslam|orb.?slam|ros|imu|sensor|camera|teleop|lidar|robot', re.I)


def command(args):
    q = subprocess.run(args, capture_output=True, text=True, timeout=30)
    return {'returncode': q.returncode, 'stdout': q.stdout}


def selected_files(root):
    for directory, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(n for n in dirs if n not in SKIP and not n.endswith('.egg-info')
                         and not (Path(directory) / n).is_symlink())
        for name in sorted(files):
            p = Path(directory) / name
            if p.is_symlink():
                yield {'path': str(p), 'symlink': os.readlink(p)}
                continue
            if not p.is_file():
                continue
            s = p.stat()
            yield {'path': str(p), 'bytes': s.st_size, 'mode': oct(s.st_mode & 0o777),
                   'mtime_ns': s.st_mtime_ns}


def inventory():
    dt = Path('/sys/firmware/devicetree/base/compatible')
    assert dt.exists() and b'xiaomi,sagit' in dt.read_bytes().split(b'\0'), 'Mi6 sagit required'
    home = Path.home()
    roots = [p for p in home.iterdir() if p.is_dir() and not p.is_symlink()
             and (RELEVANT.search(p.name) or p.name.startswith(('ws_', 'ros2_')))]
    roots.sort()
    r = {'at': datetime.datetime.now().astimezone().isoformat(),
         'scope': 'Read-only software inventory; no movement or service mutation',
         'model': Path('/sys/firmware/devicetree/base/model').read_text().rstrip('\0'),
         'kernel': os.uname().release,
         'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
         'home': str(home), 'roots': {}, 'candidates': {}, 'active_project_links': {},
         'packages': [], 'system_units': [], 'user_units': []}
    for root in roots:
        r['roots'][str(root)] = list(selected_files(root))
        for name in ('active-project', 'latest'):
            p = root / name
            if p.is_symlink(): r['active_project_links'][str(p)] = os.readlink(p)
    locations = [home/'.local/bin', home/'.local/lib', home/'.local/share/applications',
                 home/'.config/systemd/user', Path('/usr/local/bin'), Path('/usr/local/sbin'),
                 Path('/usr/local/libexec'), Path('/etc/systemd/system'),
                 Path('/etc/udev/rules.d'), Path('/etc/modprobe.d')]
    for folder in locations:
        if not folder.is_dir(): continue
        entries = []
        for item in sorted(folder.iterdir()):
            if RELEVANT.search(item.name):
                entries.extend(selected_files(item) if item.is_dir() and not item.is_symlink()
                               else [{'path':str(item),'symlink':os.readlink(item)}] if item.is_symlink()
                               else [{'path':str(item),'bytes':item.stat().st_size}])
        r['candidates'][str(folder)] = entries
    q = command(['dpkg-query','-W','-f','${binary:Package}\t${Version}\t${Architecture}\n'])
    assert q['returncode'] == 0
    r['packages'] = [line for line in q['stdout'].splitlines()
                     if RELEVANT.search(line) or re.search(r'clang|pangolin|opencv|eigen|ceres|virtualgl|tigervnc|x11vnc|qtbase|libgl|mesa',line,re.I)]
    for user, key in ((False,'system_units'),(True,'user_units')):
        args = ['systemctl'] + (['--user'] if user else [])
        q = command(args+['list-unit-files','--no-pager','--no-legend'])
        r[key] = [line for line in q['stdout'].splitlines() if RELEVANT.search(line)]
    return r


if __name__ == '__main__':
    print(json.dumps(inventory(), ensure_ascii=False, indent=2))
