"""Synthetic scan boundaries and PTY lifetime checks; no hardware access."""
import hashlib
import json
import os
from pathlib import Path
import pty
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from delta2c_live_stream import ScanBuilder


def point(angle, valid=True, distance=5000):
    return {'angle_deg': angle, 'angle_in_range': True, 'display_keep': valid,
            'distance_mm': distance, 'q': 10 if valid else 0}


def frame(start, end):
    payload = bytes([145])+bytes(2)+start.to_bytes(2, 'big')+end.to_bytes(2, 'big')
    payload += bytes([10])+int(20000).to_bytes(2, 'big')
    data = bytes([0xaa])+(8+len(payload)).to_bytes(2, 'big')+bytes([0x13, 0x61, 0xad])+len(payload).to_bytes(2, 'big')+payload
    return data+(sum(data)&65535).to_bytes(2, 'big')


class ScanTests(unittest.TestCase):
    def test_discard_partial_wrap_and_preserve_distance(self):
        builder = ScanBuilder()
        self.assertEqual(builder.add([point(350), point(359)]), [])
        self.assertEqual(builder.add([point(1), point(90, False), point(180), point(270), point(359)]), [])
        result = builder.add([point(0), point(10)])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['points_total'], 5)
        self.assertEqual(result[0]['valid_points'], 4)
        self.assertEqual(result[0]['points'][0][3], 5)
        self.assertEqual(builder.total, 2)

    def test_multiple_wraps_one_chunk(self):
        builder = ScanBuilder()
        scans = builder.add([point(x) for x in [350, 0, 90, 180, 270, 359, 0, 90, 180, 270, 359, 0]])
        self.assertEqual([s['sequence'] for s in scans], [1, 2])
        self.assertEqual([s['points_total'] for s in scans], [5, 5])

    @unittest.skipUnless(sys.platform.startswith('linux') and shutil.which('fuser'), 'Linux + fuser required')
    def test_stop_and_stdin_eof_release_serial(self):
        base = Path(__file__).resolve().parents[1]
        for stop_command in (True, False):
            with self.subTest(stop_command=stop_command), tempfile.TemporaryDirectory() as temp:
                master, slave = pty.openpty()
                name = os.ttyname(slave)
                os.close(slave)
                physical = Path(temp)/'physical.json'
                physical.write_text(json.dumps({'tx_to_rx_confirmed': True, 'common_ground_including_adapter': True,
                                                'adapter_tx_dtr_rts_disconnected': True}))
                out = Path(temp)/'capture'
                proc = subprocess.Popen([sys.executable, str(base/'tools/delta2c_live_stream.py'),
                            '--port', name, '--out', str(out), '--physical-json', str(physical)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                try:
                    deadline = time.monotonic()+4
                    while not (out/'metadata.json').exists() and proc.poll() is None and time.monotonic()<deadline:
                        time.sleep(.01)
                    self.assertIsNone(proc.poll())
                    payload = b''.join(frame(angle, angle+100) for angle in [35000, 0, 9000, 18000, 27000, 35000, 0])
                    os.write(master, payload)
                    deadline = time.monotonic()+3
                    while (out/'raw.bin').stat().st_size < len(payload) and time.monotonic()<deadline:
                        time.sleep(.01)
                    if stop_command:
                        proc.stdin.write('stop\n')
                        proc.stdin.flush()
                    stdout, stderr = proc.communicate(timeout=4)
                    self.assertEqual(proc.returncode, 0, (stdout, stderr))
                    self.assertEqual((out/'raw.bin').read_bytes(), payload)
                    messages = [json.loads(line) for line in stdout.splitlines()]
                    self.assertTrue(any(row['kind'] == 'scan' for row in messages))
                    self.assertEqual(messages[-1]['status'], 'stopped')
                    meta = json.loads((out/'metadata.json').read_text())
                    self.assertEqual(meta['raw_sha256'], hashlib.sha256(payload).hexdigest())
                    # Reopening proves TIOCEXCL was cleared on both clean stop paths.
                    reopened = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY)
                    os.close(reopened)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.communicate()
                    os.close(master)
