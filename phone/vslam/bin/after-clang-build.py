from pathlib import Path
import subprocess,time,json
root=Path.home()/'vslam'
for _ in range(720):
 state=subprocess.run(['systemctl','--user','is-active','mi6-orb-clang-build.service'],capture_output=True,text=True).stdout.strip()
 if state!='active':break
 time.sleep(10)
else:raise SystemExit('Still compiling after observation window; no test started')
log=(root/'logs/orb-clang-build.log').read_text(errors='replace')
if 'MI6_ORB_CLANG_BUILD_OK' not in log:raise SystemExit('Build did not pass; no test started')
result=subprocess.run(['systemd-run','--user','--collect','--unit=mi6-orb-selftest','--setenv=MI6_ORB_SOURCE='+str(root/'src/ORB_SLAM3-clang'),'--setenv=MI6_ORB_BINARY='+str(root/'clang-bin/mi6_mono'),'/bin/bash','-c','exec /bin/bash "$HOME/vslam/bin/selftest-phone.sh" > "$HOME/vslam/logs/selftest-driver.log" 2>&1'])
raise SystemExit(result.returncode)
