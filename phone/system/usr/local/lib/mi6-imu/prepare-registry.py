#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read the phone's original persist calibration; never writes a partition."""
import os,stat,subprocess,tempfile
from pathlib import Path
p=Path('/var/lib/mi6-imu');p.mkdir(mode=0o700,parents=True,exist_ok=True)
if p.is_symlink() or p.stat().st_uid != 0:raise RuntimeError('Unsafe registry directory')
p.chmod(0o700);target=p/'registry.bin'
if target.exists():
 if target.is_symlink() or not target.is_file() or target.stat().st_uid != 0:raise RuntimeError('Unsafe registry file')
 if target.stat().st_size < 0x611c:raise RuntimeError('Incomplete private registry')
 target.chmod(0o600);raise SystemExit(0)
source=Path('/dev/disk/by-partlabel/persist').resolve(strict=True)
if not stat.S_ISBLK(source.stat().st_mode):raise RuntimeError('persist is not a block device')
with tempfile.TemporaryDirectory(prefix='.prepare-',dir=p)as tmp:
 out=Path(tmp)/'registry.bin'
 subprocess.run(['debugfs','-R',f'dump /sensors/sns.reg {out}',str(source)],check=True,stdout=subprocess.DEVNULL)
 if not out.is_file()or out.stat().st_size<0x611c:raise RuntimeError('Original sensors/sns.reg is missing or incomplete')
 out.chmod(0o600)
 with out.open('rb')as f:os.fsync(f.fileno())
 os.replace(out,target)
fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY)
try:os.fsync(fd)
finally:os.close(fd)
