#!/usr/bin/env python3
"""Linux passive UART capture using the Python standard library; never writes UART bytes."""
import argparse
import datetime as dt
import fcntl
import glob
import hashlib
import json
import os
from pathlib import Path
import platform
import select
import signal
import subprocess
import termios
import time
from delta2c_ports import resolve_port


def now():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat()


def identity(port):
    result = {'device': port, 'resolved': os.path.realpath(port), 'usb': {}}
    node = Path('/sys/class/tty') / Path(result['resolved']).name / 'device'
    if node.exists():
        for parent in [node.resolve(), *node.resolve().parents]:
            if (parent / 'idVendor').exists():
                result['usb_path'] = str(parent)
                for key in ('idVendor', 'idProduct', 'manufacturer', 'product', 'serial'):
                    if (parent / key).exists():
                        result['usb'][key] = (parent / key).read_text().strip()
                break
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--list', action='store_true')
    p.add_argument('--port')
    p.add_argument('--baud', type=int, default=115200)
    p.add_argument('--seconds', type=float, default=15)
    p.add_argument('--out', type=Path)
    p.add_argument('--physical-json', type=Path)
    p.add_argument('--wiring-confirmed', action='store_true',
                   help='Use only after confirming target, power, T→RX, common ground, RX compatibility, and TX/DTR/RTS disconnected')
    a = p.parse_args()
    if a.list:
        print(json.dumps([identity(x) for x in sorted(set(glob.glob('/dev/ttyUSB*') +
                         glob.glob('/dev/ttyACM*')))], ensure_ascii=False, indent=2))
        return
    if not a.port or not a.out or not a.wiring_confirmed:
        p.error('--port, --out and --wiring-confirmed are required for capture')
    try:
        a.port = resolve_port(a.port)
    except ValueError as exc:
        p.error(str(exc))
    baud = getattr(termios, 'B' + str(a.baud), None)
    if baud is None or not 0 < a.seconds <= 300:
        p.error('Unsupported baud or duration (0 < seconds <= 300)')
    if not Path(a.port).exists():
        p.error('Serial port does not exist')
    # A cooperating lock alone cannot detect existing serial monitors.
    if not __import__('shutil').which('fuser'):
        p.error('fuser is required to check existing port users')
    occupied = subprocess.run(['fuser', a.port], capture_output=True, text=True)
    if occupied.returncode != 1 or occupied.stdout.strip():
        p.error('Port is in use or occupation check failed: ' + occupied.stdout + occupied.stderr)
    physical = json.loads(a.physical_json.read_text()) if a.physical_json else {'status': 'unknown'}
    a.out.mkdir(parents=True, exist_ok=False)
    meta = {'started_at': now(), 'ended_at': None, 'timezone': 'Asia/Shanghai',
            'software_observed': {'system': platform.platform(), 'python': platform.python_version(),
                'hostname': platform.node(), 'serial': identity(a.port), 'baud': a.baud,
                'data_bits': 8, 'parity': 'none', 'stop_bits': 1,
                'flow_control': 'none', 'open_mode': 'O_RDONLY|O_NONBLOCK',
                'dtr_rts': 'no explicit ioctl; opening driver may change lines',
                'requested_seconds': a.seconds,
                'source_sha256': {f.name: hashlib.sha256(f.read_bytes()).hexdigest()
                                  for f in Path(__file__).parent.glob('*.py')}},
            'user_provided': physical, 'parser_inferred': {}, 'total_bytes': 0,
            'status': 'initializing', 'error': None}
    stop = [False]
    def interrupted(*_):
        stop[0] = True
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, interrupted)
    fd = None
    original = None
    digest = hashlib.sha256()
    start = time.monotonic()
    try:
        with (a.out / 'raw.bin').open('xb') as raw, (a.out / 'chunks.jsonl').open('x') as chunks:
            fd = os.open(a.port, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.ioctl(fd, termios.TIOCEXCL)
            original = termios.tcgetattr(fd)
            attrs = termios.tcgetattr(fd)
            attrs[0] = attrs[1] = attrs[3] = 0
            attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
            attrs[4] = attrs[5] = baud
            attrs[6][termios.VMIN] = 0
            attrs[6][termios.VTIME] = 0
            termios.tcsetattr(fd, termios.TCSANOW, attrs)
            start = time.monotonic()
            meta['started_at'] = now()
            meta['status'] = 'capturing'
            (a.out / 'metadata.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2))
            while not stop[0] and time.monotonic() - start < a.seconds:
                ready, _, _ = select.select([fd], [], [], min(.2, max(0, a.seconds - (time.monotonic()-start))))
                if not ready:
                    continue
                try:
                    data = os.read(fd, 65536)
                except BlockingIOError:
                    continue
                if not data:
                    meta['status'] = 'disconnected'
                    break
                raw.write(data)
                raw.flush()
                digest.update(data)
                chunks.write(json.dumps({'received_at': now(), 'elapsed_seconds': time.monotonic()-start,
                                         'raw_offset': meta['total_bytes'], 'length': len(data)}) + '\n')
                chunks.flush()
                meta['total_bytes'] += len(data)
            if meta['status'] == 'capturing':
                meta['status'] = 'interrupted' if stop[0] else 'completed'
    except Exception as exc:
        meta['status'], meta['error'] = 'error', repr(exc)
    finally:
        if fd is not None:
            try:
                if original is not None:
                    termios.tcsetattr(fd, termios.TCSANOW, original)
            except OSError:
                pass
            finally:
                try:
                    fcntl.ioctl(fd, termios.TIOCNXCL)
                except OSError:
                    pass
                os.close(fd)
        meta['ended_at'] = now()
        meta['duration_seconds'] = time.monotonic() - start
        meta['raw_sha256'] = digest.hexdigest()
        (a.out / 'metadata.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    return int(meta['status'] == 'error')


if __name__ == '__main__':
    raise SystemExit(main())
