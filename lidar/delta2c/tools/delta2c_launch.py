#!/usr/bin/env python3
"""Authenticate SSH interactively if needed, then open the viewer. No stored passwords."""
import os
from pathlib import Path
import subprocess
import sys
from delta2c_settings import ROOT, load_settings, ssh_base


def main():
    settings = load_settings()
    if settings.mode == 'ssh':
        runtime = Path(settings.socket).parent
        if runtime.is_symlink():
            raise SystemExit('SSH runtime directory must not be a symlink')
        runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
        if runtime.stat().st_uid != os.getuid():
            raise SystemExit('SSH runtime directory is owned by another user')
        runtime.chmod(0o700)
        target = settings.user+'@'+settings.host
        check = subprocess.run([*ssh_base(settings), '-O', 'check', target], capture_output=True)
        if check.returncode:
            subprocess.run([*ssh_base(settings), '-M', '-N', '-f', '-o', 'ControlPersist=600', target], check=True)
    os.execv(sys.executable, [sys.executable, str(ROOT/'tools/delta2c_live_view.py'), *sys.argv[1:]])


if __name__ == '__main__':
    main()
