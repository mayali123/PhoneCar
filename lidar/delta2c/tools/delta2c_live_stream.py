#!/usr/bin/env python3
"""Passive Linux UART to NDJSON scan stream. stdin EOF/stop releases the port."""
import argparse
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import select
import shutil
import signal
import subprocess
import sys
import termios
import time

from delta2c_capture import identity, now
from delta2c_protocol import Parser
from delta2c_ports import resolve_port


class ScanBuilder:
    """Discard the initial partial revolution; split on actual point angle wrap."""
    def __init__(self):
        self.previous = None
        self.started = False
        self.points = []
        self.total = 0
        self.sequence = 0

    def add(self, samples):
        scans = []
        for point in samples:
            if not point['angle_in_range']:
                continue
            angle = point['angle_deg']
            if self.previous is not None and self.previous - angle > 180:
                if self.started:
                    self.sequence += 1
                    scans.append({'sequence': self.sequence, 'points': self.points,
                                  'points_total': self.total, 'valid_points': len(self.points)})
                self.started = True
                self.points = []
                self.total = 0
            self.previous = angle
            self.total += 1
            if point['display_keep']:
                distance_m = point['distance_mm'] / 1000
                radians = math.radians(angle)
                self.points.append([distance_m * math.cos(radians), distance_m * math.sin(radians),
                                    point['q'], distance_m, angle])
            if self.total > 20000:
                raise ValueError('No angular wrap within 20000 points; scan assembly stopped')
        return scans


def emit(data):
    print(json.dumps(data, ensure_ascii=False, separators=(',', ':')), flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port', required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--physical-json', type=Path, required=True)
    ap.add_argument('--seconds', type=float, default=0, help='0 means until stdin closes or stop is received')
    args = ap.parse_args()
    if args.seconds < 0:
        ap.error('--seconds must be nonnegative')
    try:
        args.port = resolve_port(args.port)
    except ValueError as exc:
        ap.error(str(exc))
    physical = json.loads(args.physical_json.read_text())
    for key in ('tx_to_rx_confirmed', 'common_ground_including_adapter', 'adapter_tx_dtr_rts_disconnected'):
        if physical.get(key) is not True:
            ap.error('Receive wiring not confirmed: ' + key)
    if not shutil.which('fuser'):
        ap.error('fuser is required')
    occupied = subprocess.run(['fuser', args.port], capture_output=True, text=True)
    if occupied.returncode != 1 or occupied.stdout.strip():
        ap.error('Port in use or occupation check failed: ' + occupied.stdout + occupied.stderr)
    args.out.mkdir(parents=True, exist_ok=False)
    meta = {'session_type': 'live_point_cloud', 'started_at': now(), 'ended_at': None,
            'timezone': 'Asia/Shanghai', 'software_observed': {
                'serial': identity(args.port), 'baud': 115200, 'data_bits': 8,
                'parity': 'none', 'stop_bits': 1, 'flow_control': 'none',
                'python': platform.python_version(), 'system': platform.platform(),
                'open_mode': 'O_RDONLY|O_NONBLOCK', 'dtr_rts': 'no explicit switching',
                'source_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                  for p in Path(__file__).parent.glob('*.py')}},
            'user_provided': physical, 'total_bytes': 0, 'status': 'initializing', 'error': None}
    parser, builder = Parser(), ScanBuilder()
    digest = hashlib.sha256()
    fd, original = None, None
    stop = [False]
    def halt(*_):
        stop[0] = True
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, halt)
    start = last_status = time.monotonic()
    latest_rx = None
    total_points = 0
    last_speed = None
    rate_bytes = rate_points = 0
    byte_rate = point_rate = 0
    control = bytearray()
    stdin_fd = sys.stdin.fileno()
    try:
        with (args.out/'raw.bin').open('xb') as raw, (args.out/'chunks.jsonl').open('x') as chunks:
            fd = os.open(args.port, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.ioctl(fd, termios.TIOCEXCL)
            original = termios.tcgetattr(fd)
            attrs = termios.tcgetattr(fd)
            attrs[0] = attrs[1] = attrs[3] = 0
            attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
            attrs[4] = attrs[5] = termios.B115200
            attrs[6][termios.VMIN] = attrs[6][termios.VTIME] = 0
            termios.tcsetattr(fd, termios.TCSANOW, attrs)
            meta['status'] = 'streaming'
            meta['started_at'] = now()
            start = last_status = time.monotonic()
            (args.out/'metadata.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2))
            emit({'kind': 'started', 'run_dir': str(args.out.resolve()), 'port': args.port,
                  'started_at': meta['started_at']})
            while not stop[0]:
                current = time.monotonic()
                if args.seconds and current - start >= args.seconds:
                    break
                ready, _, _ = select.select([fd, stdin_fd], [], [], .15)
                if stdin_fd in ready:
                    command = os.read(stdin_fd, 4096)
                    if not command:
                        break
                    control.extend(command)
                    if len(control) > 4096:
                        raise ValueError('Oversized control message')
                    while b'\n' in control:
                        line, _, rest = control.partition(b'\n')
                        control[:] = rest
                        if line.strip() == b'stop':
                            stop[0] = True
                    if stop[0]:
                        break
                if fd in ready:
                    try:
                        data = os.read(fd, 65536)
                    except BlockingIOError:
                        data = None
                    if data == b'':
                        raise OSError('Serial device disconnected')
                    if data:
                        latest_rx = time.monotonic()
                        raw.write(data)
                        raw.flush()
                        digest.update(data)
                        chunks.write(json.dumps({'received_at': now(), 'elapsed_seconds': latest_rx-start,
                                                 'raw_offset': meta['total_bytes'], 'length': len(data)})+'\n')
                        chunks.flush()
                        meta['total_bytes'] += len(data)
                        for row, points in parser.feed(data):
                            if row['speed_hz'] != '':
                                last_speed = row['speed_hz']
                            total_points += len(points)
                            for scan in builder.add(points):
                                emit({'kind': 'scan', **scan, 'elapsed': latest_rx-start,
                                      'received_at': now(), 'speed_hz': last_speed,
                                      'measurement_frames': parser.stats['measurement_frame'],
                                      'checksum_errors': parser.stats['checksum_failed_complete_candidates'],
                                      'total_bytes': meta['total_bytes']})
                current = time.monotonic()
                if current - last_status >= 1:
                    elapsed = current - last_status
                    byte_rate = (meta['total_bytes']-rate_bytes)/elapsed
                    point_rate = (total_points-rate_points)/elapsed
                    emit({'kind': 'status', 'elapsed': current-start, 'total_bytes': meta['total_bytes'],
                          'byte_rate': byte_rate, 'point_rate': point_rate, 'speed_hz': last_speed,
                          'measurement_frames': parser.stats['measurement_frame'],
                          'speed_frames': parser.stats['speed_frame'],
                          'checksum_errors': parser.stats['checksum_failed_complete_candidates'],
                          'rx_age_seconds': current-latest_rx if latest_rx else None})
                    if shutil.disk_usage(args.out).free < 200 * 1024 * 1024:
                        raise OSError('Less than 200 MiB free disk space; capture stopped')
                    last_status, rate_bytes, rate_points = current, meta['total_bytes'], total_points
            meta['status'] = 'stopped'
    except Exception as exc:
        meta['status'], meta['error'] = 'error', repr(exc)
    finally:
        parser.feed(final=True)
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
        meta.update(ended_at=now(), duration_seconds=time.monotonic()-start, raw_sha256=digest.hexdigest())
        (args.out/'metadata.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2))
        (args.out/'summary.json').write_text(json.dumps({'counts': dict(parser.stats),
                   'versions': dict(parser.versions), 'points_total': total_points,
                   'complete_scans': builder.sequence, 'raw_bytes': meta['total_bytes'],
                   'raw_sha256': meta['raw_sha256'], 'status': meta['status']}, ensure_ascii=False, indent=2))
        try:
            emit({'kind': 'stopped', 'status': meta['status'], 'error': meta['error'],
                  'total_bytes': meta['total_bytes'], 'run_dir': str(args.out.resolve())})
        except BrokenPipeError:
            pass
    return int(meta['status'] == 'error')


if __name__ == '__main__':
    raise SystemExit(main())
