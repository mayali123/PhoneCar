"""Portable configuration and command construction; contains no device credentials."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def load_settings(argv=None):
    parser = argparse.ArgumentParser(description='DELTA 2C viewer: demo, local serial, or SSH')
    parser.add_argument('--config', type=Path)
    parser.add_argument('--demo', action='store_true', help='Synthetic moving scene; never opens a serial port')
    parser.add_argument('--no-autostart', action='store_true')
    args = parser.parse_args(argv)
    config = args.config or ROOT/'config.json'
    settings = {'mode': 'demo', 'host': '', 'user': '', 'ssh_port': 22,
                'remote_dir': 'PhoneCar/lidar/delta2c', 'remote_python': 'python3',
                'serial_port': 'auto', 'physical_json': 'physical_state.json',
                'output_dir': 'runs', 'identity_file': None, 'known_hosts': None,
                'host_key_alias': None, 'socket': None}
    if not args.demo and (args.config or config.exists()):
        try:
            values = json.loads(config.read_text())
            if not isinstance(values, dict):
                raise ValueError('Configuration must be a JSON object')
            unknown = set(values)-set(settings)
            if unknown:
                raise ValueError('Unknown configuration fields: '+', '.join(sorted(unknown)))
            settings.update(values)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    if args.demo:
        settings['mode'] = 'demo'
    settings['no_autostart'] = args.no_autostart
    if settings['mode'] not in ('demo', 'local', 'ssh'):
        parser.error('mode must be demo, local, or ssh')
    for key in ('serial_port', 'physical_json', 'output_dir', 'remote_dir', 'remote_python'):
        if not isinstance(settings[key], str) or not settings[key] or '\x00' in settings[key]:
            parser.error('Invalid '+key)
    if settings['mode'] == 'ssh':
        if not isinstance(settings['host'], str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]*', settings['host']):
            parser.error('Set a valid SSH host')
        if not isinstance(settings['user'], str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]*', settings['user']):
            parser.error('Set a valid SSH user')
        if type(settings['ssh_port']) is not int or not 1 <= settings['ssh_port'] <= 65535:
            parser.error('ssh_port must be between 1 and 65535')
        if settings['remote_dir'].startswith(('-', '~')):
            parser.error('remote_dir must be absolute or relative to the remote home, without ~')
        if not settings['socket']:
            fingerprint = hashlib.sha256(f"{settings['user']}@{settings['host']}:{settings['ssh_port']}".encode()).hexdigest()[:16]
            runtime = Path(tempfile.gettempdir())/f'delta2c-ssh-{os.getuid()}'
            settings['socket'] = str(runtime/(fingerprint+'.sock'))
        for key in ('identity_file', 'known_hosts', 'socket'):
            if settings[key] is not None:
                path = Path(settings[key]).expanduser()
                settings[key] = str((config.parent/path).resolve() if not path.is_absolute() else path)
    return argparse.Namespace(**settings)


def ssh_base(settings):
    command = ['ssh', '-p', str(settings.ssh_port), '-S', settings.socket,
               '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=8',
               '-o', 'ServerAliveInterval=5', '-o', 'ServerAliveCountMax=2']
    if settings.known_hosts:
        command += ['-o', 'UserKnownHostsFile='+settings.known_hosts]
    if settings.identity_file:
        command += ['-i', settings.identity_file, '-o', 'IdentitiesOnly=yes']
    if settings.host_key_alias:
        command += ['-o', 'HostKeyAlias='+settings.host_key_alias]
    return command


def stream_command(settings, run):
    if settings.mode == 'demo':
        return [sys.executable, '-u', str(ROOT/'tools/delta2c_demo_stream.py')]
    options = ['--port', settings.serial_port, '--out', str(Path(settings.output_dir)/run),
               '--physical-json', settings.physical_json]
    if settings.mode == 'local':
        return [sys.executable, '-u', str(ROOT/'tools/delta2c_live_stream.py'), *options]
    remote = 'cd '+shlex.quote(settings.remote_dir)+' && exec '+shlex.join([
        settings.remote_python, '-u', 'tools/delta2c_live_stream.py', *options])
    return [*ssh_base(settings), '-T', '-o', 'BatchMode=yes',
            settings.user+'@'+settings.host, remote]
