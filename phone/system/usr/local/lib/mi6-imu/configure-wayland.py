#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Select the validated native session; does not restart GDM or log users out."""
import os,shutil,subprocess,re
from pathlib import Path
assert os.geteuid()==0
assert b'xiaomi,sagit'in Path('/sys/firmware/devicetree/base/compatible').read_bytes().split(b'\0')
p=Path('/etc/gdm3/custom.conf');old=p.read_text()
backup=Path('/var/lib/mi6-validation/imu-wayland-before');backup.mkdir(parents=True,exist_ok=True);backup.chmod(0o700)
if not(backup/'custom.conf').exists():shutil.copy2(p,backup/'custom.conf')
account=Path('/var/lib/AccountsService/users/sagit')
if account.exists()and not(backup/'accounts-sagit').exists():shutil.copy2(account,backup/'accounts-sagit')
lines=old.splitlines(keepends=True);start=next((i for i,l in enumerate(lines)if l.strip()=='[daemon]'),None)
if start is None:lines=['[daemon]\n']+lines;start=0
end=next((i for i in range(start+1,len(lines))if lines[i].lstrip().startswith('[')),len(lines))
section=''.join(lines[start+1:end])
for key,value in [('WaylandEnable','true'),('DefaultSession','ubuntu-wayland.desktop')]:
 pattern=r'(?m)^\s*'+key+r'\s*=.*$'
 if re.search(pattern,section):section=re.sub(pattern,key+'='+value,section)
 else:section+=key+'='+value+'\n'
new=''.join(lines[:start+1])+section+''.join(lines[end:])
if new!=old:p.write_text(new)
for method,value in [('SetSession','ubuntu-wayland'),('SetSessionType','wayland')]:
 subprocess.run(['busctl','call','org.freedesktop.Accounts','/org/freedesktop/Accounts/User1000','org.freedesktop.Accounts.User',method,'s',value],check=True)
print('Wayland selected for sagit; active sessions were not interrupted. GDM may need reloading at the login screen.')
