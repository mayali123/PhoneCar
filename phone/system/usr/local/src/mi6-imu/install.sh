#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
set -eu
start=1
wayland=0
for option in "$@"; do
 case "$option" in --no-start) start=0;; --wayland) wayland=1;; *) echo "Unknown option: $option" >&2; exit 1;; esac
done
[ "$(id -u)" = 0 ] || { echo 'Run as root.' >&2; exit 1; }
[ "$(uname -r)" = 6.0.0-mi6-suspend1 ] || { echo 'Wrong kernel ABI.' >&2; exit 1; }
base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
[ -f "$base/mi6-smgr.ko" ] || { echo 'Place the module from build-mi6-imu.py beside install.sh.' >&2; exit 1; }
python3 - "$base" <<'PYVERIFY'
import sys,json,hashlib,struct
from pathlib import Path
base=Path(sys.argv[1]);meta=json.loads((base/'BUILD.json').read_text())
assert hashlib.sha256((base/'mi6-smgr.ko').read_bytes()).hexdigest()==meta['module_sha256'],'Module checksum mismatch'
b=Path('/sys/kernel/notes').read_bytes();o=0;build_id=None
while o+12<=len(b):
 n,d,t=struct.unpack_from('<III',b,o);o+=12
 if o+((n+3)&~3)+((d+3)&~3)>len(b):break
 name=b[o:o+n].rstrip(b'\0');o+=(n+3)&~3;value=b[o:o+d];o+=(d+3)&~3
 if name==b'GNU'and t==3:build_id=value.hex()
assert build_id=='3de9156284a1ca09f2cedb4b71c8e0a6d50d018f','Final kernel build ID mismatch'
PYVERIFY
cc -O2 -Wall -Werror "$base/registry/main.c" "$base/registry/map.c" "$base/registry/qmi/sns_reg.c" -lqrtr -o "$base/sns-reg.install"
install -d -m 755 /usr/local/lib/mi6-imu /usr/local/bin /usr/local/src/mi6-imu /usr/local/share/applications /lib/modules/6.0.0-mi6-suspend1/updates
install -m 644 "$base/mi6-smgr.ko" /lib/modules/6.0.0-mi6-suspend1/updates/mi6-smgr.ko
install -m 755 "$base/sns-reg.install" /usr/local/lib/mi6-imu/sns-reg
install -m 755 "$base/prepare-registry.py" /usr/local/lib/mi6-imu/prepare-registry.py
install -m 755 "$base/configure-wayland.py" /usr/local/lib/mi6-imu/configure-wayland.py
install -m 644 "$base/BUILD.json" /usr/local/src/mi6-imu/BUILD.json
install -m 755 "$base/mi6-imu" /usr/local/bin/mi6-imu
install -m 755 "$base/mi6-imu-monitor.py" /usr/local/bin/mi6-imu-monitor
install -m 644 "$base/mi6-imu-monitor.desktop" /usr/local/share/applications/
install -m 644 "$base/README.md" "$base/mi6-imu-monitor.py" "$base/mi6-imu-monitor.desktop" /usr/local/src/mi6-imu/
install -m 644 "$base/61-mi6-imu.rules" /etc/udev/rules.d/61-mi6-imu.rules
install -m 644 "$base/mi6-sensor-registry.service" "$base/mi6-imu.service" /etc/systemd/system/
cp -a "$base/driver" "$base/registry" /usr/local/src/mi6-imu/
depmod -a
systemctl daemon-reload
udevadm control --reload
if [ "$wayland" = 1 ]; then /usr/local/lib/mi6-imu/configure-wayland.py; fi
if [ "$start" = 1 ]; then
 systemctl enable --now mi6-sensor-registry.service mi6-imu.service
 udevadm trigger --subsystem-match=iio
fi
