"""PTY integration only: no physical radar or USB serial device is involved."""
import errno
import hashlib
import json
import os
from pathlib import Path
import pty
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


@unittest.skipUnless(sys.platform.startswith('linux') and shutil.which('fuser'), 'Linux + fuser required')
class CaptureTest(unittest.TestCase):
    def test_exact_bytes_no_transmission_and_replay(self):
        base = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(prefix='delta2c-pty-') as temp:
            master, slave = pty.openpty()
            name = os.ttyname(slave)
            os.close(slave)
            out = Path(temp)/'capture'
            proc = subprocess.Popen([sys.executable, str(base/'tools/delta2c_capture.py'),
                    '--port', name, '--seconds', '.6', '--out', str(out), '--wiring-confirmed'],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                deadline = time.monotonic()+4
                while not (out/'metadata.json').exists() and proc.poll() is None and time.monotonic() < deadline:
                    time.sleep(.01)
                payload = bytes.fromhex('AA 00 09 11 61 AE 00 01 FA 02 CE')+bytes(range(256))
                if proc.poll() is None:
                    os.write(master, payload)
                stdout, stderr = proc.communicate(timeout=5)
                self.assertEqual(proc.returncode, 0, (stdout, stderr))
                self.assertEqual((out/'raw.bin').read_bytes(), payload)
                meta = json.loads((out/'metadata.json').read_text())
                self.assertEqual(meta['total_bytes'], len(payload))
                self.assertEqual(meta['raw_sha256'], hashlib.sha256(payload).hexdigest())
                self.assertEqual(sum(json.loads(x)['length'] for x in (out/'chunks.jsonl').read_text().splitlines()), len(payload))
                # select also signals EOF/EIO after the slave closes; that is not output.
                transmitted = b''
                if select.select([master], [], [], 0)[0]:
                    try:
                        transmitted = os.read(master, 4096)
                    except OSError as exc:
                        if exc.errno != errno.EIO:
                            raise
                self.assertEqual(transmitted, b'')
                subprocess.run([sys.executable, str(base/'tools/delta2c_analyze.py'), str(out/'raw.bin')],
                               check=True, capture_output=True, text=True)
                summary = json.loads((out/'summary.json').read_text())
                self.assertEqual(summary['counts']['speed_frame'], 1)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate()
                os.close(master)
