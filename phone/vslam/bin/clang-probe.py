from pathlib import Path
import subprocess,shlex,time,resource,json
root=Path.home()/'vslam';src=root/'src/ORB_SLAM3';out=root/'checks';out.mkdir(exist_ok=True)
flags={}
for line in (src/'build/CMakeFiles/ORB_SLAM3.dir/flags.make').read_text().splitlines():
 if ' = ' in line:
  k,v=line.split(' = ',1);flags[k]=shlex.split(v)
cmd=['clang++-14']+flags['CXX_DEFINES']+flags['CXX_INCLUDES']+flags['CXX_FLAGS']+['-O2','-c',str(src/'src/Tracking.cc'),'-o',str(out/'clang-Tracking.o')]
# Generic ARMv8-A works on both CPU clusters and keeps ABI identical.
cmd=[x.replace('-march=native','-march=armv8-a') for x in cmd]
t=time.monotonic()
with (root/'logs/clang-probe.log').open('w') as log:r=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT)
report={'returncode':r.returncode,'elapsed_seconds':time.monotonic()-t,'maxrss_kib':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,'command':cmd,'object_bytes':(out/'clang-Tracking.o').stat().st_size if (out/'clang-Tracking.o').exists() else 0}
(root/'logs/clang-probe.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2));raise SystemExit(r.returncode)
