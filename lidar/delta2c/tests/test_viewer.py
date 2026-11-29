"""Optional Qt integration: actual demo subprocess, no serial or SSH."""
import importlib.util
import os
from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))


@unittest.skipUnless(importlib.util.find_spec('PySide6'), 'Install requirements-viewer.txt for Qt tests')
class ViewerTests(unittest.TestCase):
    def test_demo_refresh_pause_controls_and_close(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtCore import QProcess
        from PySide6.QtWidgets import QApplication
        from delta2c_live_view import Window
        from delta2c_settings import load_settings
        app = QApplication.instance() or QApplication([])
        settings = load_settings(['--demo', '--no-autostart'])
        window = Window(settings)
        window.show()
        def until(predicate, seconds=4):
            deadline = time.monotonic()+seconds
            while not predicate() and time.monotonic()<deadline:
                app.processEvents()
                time.sleep(.01)
            self.assertTrue(predicate(), window.status.text()+' '+window.stderr_buffer)
        try:
            window.start()
            until(lambda: window.latest is not None and window.latest['sequence']>=3)
            self.assertTrue(window.demo)
            self.assertIn('无硬件', window.windowTitle())
            previous = window.latest['sequence']
            frozen = list(window.canvas.scans)
            window.pause_button.setChecked(True)
            until(lambda: window.latest['sequence']>previous+1)
            self.assertEqual(window.canvas.scans, frozen)
            window.pause_button.setChecked(False)
            self.assertEqual(window.canvas.scans[-1], window.latest['points'])
            window.range_box.setValue(4)
            window.rotation.setValue(90)
            window.mirror.setChecked(True)
            self.assertEqual(window.canvas.range_m, 4)
            self.assertEqual(window.canvas.rotation, 90)
            self.assertTrue(window.canvas.mirror)
            window.clear()
            self.assertFalse(window.canvas.scans)
            window.close()
            until(lambda: window.process.state() == QProcess.ProcessState.NotRunning)
        finally:
            if window.process.state() != QProcess.ProcessState.NotRunning:
                window.process.kill()
                window.process.waitForFinished(2000)
            window.close()
