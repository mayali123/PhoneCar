import json
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from delta2c_demo_stream import make_scan


class DemoTests(unittest.TestCase):
    def test_scene_is_labeled_synthetic_and_moves(self):
        first, second = make_scan(1, 0), make_scan(2, 1)
        self.assertEqual(first['source'], 'synthetic_demo')
        self.assertEqual(first['valid_points'], 360)
        self.assertEqual(first['measurement_frames'], 0)
        self.assertNotEqual(first['points'], second['points'])

    def test_demo_stream_stops_cleanly(self):
        base = Path(__file__).resolve().parents[1]
        proc = subprocess.Popen([sys.executable, '-u', str(base/'tools/delta2c_demo_stream.py')],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            self.assertTrue(select.select([proc.stdout], [], [], 3)[0])
            self.assertEqual(json.loads(proc.stdout.readline())['source'], 'synthetic_demo')
            stdout, stderr = proc.communicate('stop\n', timeout=3)
            self.assertEqual(proc.returncode, 0, stderr)
            self.assertEqual(json.loads(stdout.splitlines()[-1])['kind'], 'stopped')
        finally:
            if proc.poll() is None:
                proc.kill(); proc.communicate()

    def test_synthetic_capture_cannot_pass_hardware_acceptance(self):
        base = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'synthetic'
            subprocess.run([sys.executable, str(base/'examples/make_synthetic_capture.py'),
                            '--out', str(out), '--scans', '2'], check=True, capture_output=True)
            subprocess.run([sys.executable, str(base/'tools/delta2c_analyze.py'), str(out/'raw.bin')],
                           check=True, capture_output=True)
            summary = json.loads((out/'summary.json').read_text())
            self.assertTrue(summary['synthetic_data'])
            self.assertIsNone(summary['evidence_level'])
            self.assertEqual(summary['counts']['measurement_frame'], 72)
            self.assertEqual(summary['points_total'], 720)
