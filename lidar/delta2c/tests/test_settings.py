import contextlib
import io
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from delta2c_ports import resolve_port
from delta2c_settings import load_settings, stream_command


class SettingsTests(unittest.TestCase):
    def config(self, values):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        p = Path(temp.name)/'config.json'
        p.write_text(json.dumps(values))
        return p

    def test_explicit_demo_ignores_real_configuration(self):
        p = self.config({'mode': 'ssh', 'host': 'invalid host'})
        settings = load_settings(['--config', str(p), '--demo'])
        self.assertEqual(settings.mode, 'demo')
        command = stream_command(settings, 'unused')
        self.assertTrue(command[2].endswith('delta2c_demo_stream.py'))
        self.assertNotIn('ssh', command)

    def test_local_configuration_and_command(self):
        p = self.config({'mode': 'local', 'serial_port': '/dev/ttyUSB7'})
        settings = load_settings(['--config', str(p)])
        cmd = stream_command(settings, 'session')
        self.assertIn('/dev/ttyUSB7', cmd)
        self.assertEqual(cmd[cmd.index('--out')+1], 'runs/session')

    def test_ssh_command_quotes_remote_path_and_preserves_host_check(self):
        directory = 'project with spaces; not a command'
        p = self.config({'mode': 'ssh', 'host': 'phone.local', 'user': 'testuser',
                         'remote_dir': directory, 'ssh_port': 2222,
                         'known_hosts': 'hosts', 'identity_file': 'identity'})
        settings = load_settings(['--config', str(p)])
        cmd = stream_command(settings, 'session')
        self.assertEqual(cmd[0], 'ssh')
        self.assertIn('StrictHostKeyChecking=yes', cmd)
        self.assertIn('BatchMode=yes', cmd)
        self.assertIn('testuser@phone.local', cmd)
        self.assertEqual(shlex.split(cmd[-1])[1], directory)
        self.assertEqual(settings.known_hosts, str(p.parent/'hosts'))

    def test_rejects_invalid_or_unknown_settings(self):
        for values in ({'mode': 'bad'}, {'mode':'ssh','host':'-bad','user':'test'},
                       {'mode':'ssh','host':'phone.local','user':'test','ssh_port':0},
                       {'password':'do-not-store-passwords-in-config'}):
            with self.subTest(values=values), contextlib.redirect_stderr(io.StringIO()):
                p = self.config(values)
                with self.assertRaises(SystemExit):
                    load_settings(['--config', str(p)])

    def test_auto_port_requires_exactly_one_device(self):
        with patch('delta2c_ports.glob.glob', side_effect=[[], []]):
            with self.assertRaises(ValueError): resolve_port('auto')
        with patch('delta2c_ports.glob.glob', side_effect=[['/dev/ttyUSB7'], []]):
            self.assertEqual(resolve_port('auto'), '/dev/ttyUSB7')
        with patch('delta2c_ports.glob.glob', side_effect=[['/dev/ttyUSB7'], ['/dev/ttyACM1']]):
            with self.assertRaises(ValueError): resolve_port('auto')
        self.assertEqual(resolve_port('/dev/custom'), '/dev/custom')

    def test_launcher_preserves_relative_config_when_started_outside_component(self):
        from delta2c_launch import main
        previous = Path.cwd()
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/'demo.json').write_text('{"mode":"demo"}')
            try:
                os.chdir(tmp)
                with patch('sys.argv', ['delta2c_launch.py','--config','demo.json']), \
                     patch('delta2c_launch.os.execv', side_effect=RuntimeError('exec intercepted')):
                    with self.assertRaisesRegex(RuntimeError, 'exec intercepted'):
                        main()
                self.assertEqual(Path.cwd(), Path(tmp))
            finally:
                os.chdir(previous)
