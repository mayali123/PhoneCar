#!/usr/bin/env python3
"""Exercise the real ROS node, a PTY serial stream, and hot-unplug/reconnect."""
import json
import os
from pathlib import Path
import pty
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time

import rclpy
from leap_serial_bridge.protocol import SCHEMA, checksum
from verify_topics import Probe


def encode(mid, values, sequence):
    meta = SCHEMA[str(mid)]
    payload = bytearray(meta['max_length'])
    for key, value in values.items():
        field = meta['fields'][key]
        args = value if field['count'] else [value]
        struct.pack_into('<'+str(field['count'] or 1)+field['type'], payload, field['offset'], *args)
    payload = payload.rstrip(b'\0') or b'\0'
    header = bytes([len(payload), 0, 0, sequence % 256, 1, 1])+mid.to_bytes(3, 'little')
    return b'\xfd'+header+payload+struct.pack('<H', checksum(header+payload+bytes([meta['crc']])))


def main():
    workspace = Path(__file__).resolve().parents[1]
    output = workspace/'evidence'
    output.mkdir(exist_ok=True)
    stop = threading.Event()
    writer_errors = []
    descriptors = []
    with tempfile.TemporaryDirectory(prefix='leap-pty-') as tmp:
        link = Path(tmp)/'serial'
        master, slave = pty.openpty()
        descriptors.extend([master, slave])
        link.symlink_to(os.ttyname(slave))
        with (output/'ros-pty-node.log').open('w') as log:
            child = subprocess.Popen([sys.executable, '-m', 'leap_serial_bridge.node', '--ros-args',
                                      '-p', 'device:='+str(link), '-p', 'reconnect_seconds:=0.3',
                                      '-r', '__ns:=/leap_test'], stdout=log, stderr=subprocess.STDOUT)

            def writer():
                nonlocal master
                started = time.monotonic()
                swapped = False
                step = sequence = 0
                try:
                    while not stop.wait(.05):
                        elapsed = time.monotonic()-started
                        if elapsed < 1:
                            continue
                        if elapsed > 5 and not swapped:
                            os.close(master)
                            descriptors.remove(master)
                            time.sleep(.4)
                            master, new_slave = pty.openpty()
                            descriptors.extend([master, new_slave])
                            replacement = Path(tmp)/'next'
                            replacement.symlink_to(os.ttyname(new_slave))
                            replacement.replace(link)
                            swapped = True
                            step = 0
                        ms = 10000+step*50
                        messages = [(31, dict(time_boot_ms=ms, q1=1.)),
                                    (26, dict(time_boot_ms=ms, zacc=1000)),
                                    (331, dict(time_usec=ms*1000, frame_id=21, child_frame_id=12,
                                               q=[1., 0., 0., 0.], pose_covariance=[float('nan')]+[0.]*20,
                                               velocity_covariance=[float('nan')]+[0.]*20))]
                        if step % 2 == 0:
                            messages += [(132, dict(time_boot_ms=ms, type=1, min_distance=2,
                                                    max_distance=400, current_distance=100)),
                                         (254, dict(time_boot_ms=ms, ind=1, value=0.)),
                                         (339, dict(index=0, frequency=60.)),
                                         (339, dict(index=1, frequency=-60.))]
                            for offset in (0, 72, 144, 216, 288):
                                messages.append((330, dict(time_usec=ms*1000, distances=[100]*72,
                                                           increment=1, increment_f=1., angle_offset=float(offset),
                                                           min_distance=2, max_distance=1200, frame=12)))
                        if step % 20 == 0:
                            messages.append((147, dict(voltages=[7400]+[65535]*9,
                                                        battery_remaining=50, current_battery=-1, temperature=32767)))
                        for mid, fields in messages:
                            os.write(master, encode(mid, fields, sequence))
                            sequence += 1
                        step += 1
                except BaseException as error:
                    writer_errors.append(str(error))

            rclpy.init()
            probe = Probe('leap_test')
            thread = threading.Thread(target=writer, daemon=True)
            thread.start()
            try:
                deadline = time.monotonic()+11
                while time.monotonic() < deadline:
                    rclpy.spin_once(probe, timeout_sec=.1)
                report = probe.report()
                report['writer_errors'] = writer_errors
                report['reconnected'] = int(report['latest'].get('diagnostics', {}).get('values', {}).get('connections', 0)) >= 2
                report['passed'] = report['passed'] and report['reconnected'] and not writer_errors
                (output/'ros-pty-integration.json').write_text(json.dumps(report, indent=2)+'\n')
                print(json.dumps(report, indent=2))
                return 0 if report['passed'] else 1
            finally:
                stop.set()
                thread.join(timeout=2)
                child.send_signal(signal.SIGINT)
                child.wait(timeout=5)
                for fd in descriptors:
                    os.close(fd)
                probe.destroy_node()
                rclpy.shutdown()


if __name__ == '__main__':
    raise SystemExit(main())
