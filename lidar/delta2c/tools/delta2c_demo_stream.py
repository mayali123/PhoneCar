#!/usr/bin/env python3
"""Synthetic moving circle inside a rectangle. No serial, GPIO, network, or raw capture."""
import json
import math
import os
import select
import sys
import time


def make_scan(sequence, elapsed, angle_offset=0.0):
    points = []
    cx, cy, circle_radius = .75+.35*math.sin(elapsed), .5, .25
    for index in range(360):
        angle = index+angle_offset
        a = math.radians(angle)
        dx, dy = math.cos(a), math.sin(a)
        wall_x = 2.2/abs(dx) if abs(dx)>1e-9 else float('inf')
        wall_y = 1.6/abs(dy) if abs(dy)>1e-9 else float('inf')
        distance = min(wall_x, wall_y)
        projection = cx*dx+cy*dy
        disc = projection**2-(cx**2+cy**2-circle_radius**2)
        if disc >= 0 and projection-math.sqrt(disc)>0:
            distance = min(distance, projection-math.sqrt(disc))
        points.append([distance*dx, distance*dy, 100, distance, float(angle)])
    return {'kind': 'scan', 'source': 'synthetic_demo', 'sequence': sequence, 'points': points,
            'points_total': len(points), 'valid_points': len(points), 'speed_hz': 7.3,
            'measurement_frames': 0, 'checksum_errors': 0, 'total_bytes': 0, 'elapsed': elapsed}


def emit(data):
    print(json.dumps(data, separators=(',', ':')), flush=True)


def main():
    emit({'kind': 'started', 'source': 'synthetic_demo', 'run_dir': '', 'port': 'none'})
    start = time.monotonic()
    sequence = 0
    pending = bytearray()
    while True:
        readable, _, _ = select.select([sys.stdin.fileno()], [], [], 1/7.3)
        if readable:
            data = os.read(sys.stdin.fileno(), 4096)
            if not data:
                break
            pending.extend(data)
            while b'\n' in pending:
                line, _, rest = pending.partition(b'\n')
                pending[:] = rest
                if line.strip() == b'stop':
                    emit({'kind': 'stopped', 'status': 'stopped', 'error': None, 'source': 'synthetic_demo'})
                    return
        sequence += 1
        elapsed = time.monotonic()-start
        emit(make_scan(sequence, elapsed))
        if sequence % 7 == 0:
            emit({'kind': 'status', 'source': 'synthetic_demo', 'point_rate': 360*7.3,
                  'speed_hz': 7.3, 'total_bytes': 0, 'speed_frames': 0, 'measurement_frames': 0,
                  'checksum_errors': 0, 'elapsed': elapsed, 'rx_age_seconds': None})
    emit({'kind': 'stopped', 'status': 'stopped', 'error': None, 'source': 'synthetic_demo'})


if __name__ == '__main__':
    main()
