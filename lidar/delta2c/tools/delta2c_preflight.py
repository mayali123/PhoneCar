#!/usr/bin/env python3
"""Read-only Linux USB/serial inventory; no serial ports are opened."""
import datetime as dt
import glob
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess


def read(path):
    try:
        return Path(path).read_text().strip().replace('\x00', '')
    except OSError:
        return 'unknown'


def main():
    out = {'checked_at': dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(),
           'timezone': 'Asia/Shanghai', 'hostname': platform.node(),
           'model': read('/proc/device-tree/model'), 'kernel': platform.release(),
           'python': platform.python_version(), 'os_release': read('/etc/os-release'),
           'uid': os.getuid(), 'groups': os.getgroups(),
           'extcon_state': read('/sys/class/extcon/extcon0/state'),
           'usb': [], 'serial_ports': [], 'serial_aliases': {},
           'fuser_available': bool(shutil.which('fuser'))}
    usb = Path('/sys/bus/usb/devices')
    if usb.exists():
        for d in sorted(usb.iterdir()):
            if not (d/'idVendor').exists():
                continue
            row = {'sysfs_path': str(d.resolve()), 'usb_path': d.name}
            for field in ['idVendor', 'idProduct', 'manufacturer', 'product', 'serial']:
                row[field] = read(d/field)
            out['usb'].append(row)
    for port in sorted(glob.glob('/dev/ttyUSB*')+glob.glob('/dev/ttyACM*')):
        out['serial_ports'].append({'path': port, 'readable': os.access(port, os.R_OK),
                                    'writable': os.access(port, os.W_OK)})
    for alias in glob.glob('/dev/serial/by-*/*'):
        out['serial_aliases'][alias] = os.path.realpath(alias)
    out['module_files'] = [str(p) for p in Path('/lib/modules', platform.release()).rglob('*.ko')
                            if p.stem in ('ch341', 'cp210x', 'ftdi_sio', 'pl2303', 'cdc-acm', 'usbserial')]
    dmesg = subprocess.run(['dmesg'], capture_output=True, text=True)
    out['recent_usb_kernel_log'] = [line for line in dmesg.stdout.splitlines()
                                   if any(s in line.lower() for s in ('usb', 'ch341', 'cp210', 'ttyusb', 'ftdi', 'pl2303'))][-45:]
    out['dmesg_error'] = dmesg.stderr.strip() or None
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
