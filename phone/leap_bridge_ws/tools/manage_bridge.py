#!/usr/bin/env python3
"""Start/stop this workspace's background receiver without changing boot setup."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT/'run/bridge.json'


def start_time(pid):
    # After the final ')' the first field is proc field 3; starttime is 22.
    return Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[19]


def running():
    if not STATE.exists():
        return None
    try:
        state = json.loads(STATE.read_text())
        pid = state['pid']
        if state['workspace'] != str(ROOT) or start_time(pid) != state['start_time']:
            return None
        command = Path(f'/proc/{pid}/cmdline').read_bytes()
        if b'leap_serial_bridge.node' not in command:
            return None
        return pid
    except (OSError, ValueError, KeyError):
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['start', 'stop', 'status'])
    args = parser.parse_args()
    pid = running()
    if args.action == 'start':
        if pid:
            print('Already running, PID', pid)
            return
        (ROOT/'logs').mkdir(exist_ok=True)
        STATE.parent.mkdir(exist_ok=True)
        with (ROOT/'logs/bridge.log').open('a') as log:
            process = subprocess.Popen(['bash', str(ROOT/'tools/run_bridge.sh')],
                                       stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                       start_new_session=True)
        started = start_time(process.pid)
        time.sleep(1)
        if process.poll() is not None:
            raise SystemExit('Receiver exited; see '+str(ROOT/'logs/bridge.log'))
        STATE.write_text(json.dumps({'pid': process.pid, 'start_time': started,
                                     'workspace': str(ROOT)})+'\n')
        print('Started PID', process.pid, 'log:', ROOT/'logs/bridge.log')
    elif args.action == 'stop':
        if pid:
            os.kill(pid, signal.SIGINT)
            deadline = time.monotonic()+8
            while time.monotonic() < deadline and running() == pid:
                time.sleep(.1)
            if running() == pid:
                raise SystemExit('Receiver still exiting; see log')
        STATE.unlink(missing_ok=True)
        print('Stopped')
    else:
        print('Running PID '+str(pid) if pid else 'Stopped')


if __name__ == '__main__':
    main()
