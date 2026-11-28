#!/bin/bash
set -euo pipefail
root="$HOME/vslam"
src="${MI6_ORB_SOURCE:-$root/src/ORB_SLAM3}"
if [ -e "$root/active-project" ] && [ -z "${MI6_ORB_SOURCE:-}" ]; then src="$(readlink -f "$root/active-project")"; fi
exe="${MI6_ORB_BINARY:-$root/bin/mi6_mono}"
export LD_LIBRARY_PATH="$root/local/lib:$src/lib:$src/Thirdparty/DBoW2/lib:$src/Thirdparty/g2o/lib:${LD_LIBRARY_PATH:-}"
run="$root/runs/selftest-tum-fr1xyz-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$run"
ln -sfn "$run" "$root/selftest-latest"
cd "$run"
printf "%s\n" "$src" > source.txt
sha256sum "$exe" "$src/lib/libORB_SLAM3.so" "$src/Thirdparty/g2o/lib/libg2o.so" "$src/Thirdparty/DBoW2/lib/libDBoW2.so" > components.sha256
cp "$src/Examples/Monocular/TUM1.yaml" settings.yaml
printf '\nSystem.SaveAtlasToFile: "atlas"\n' >> settings.yaml
ldd "$exe" > libraries.txt
if grep -q 'not found' libraries.txt; then echo 'Missing runtime library'; exit 1; fi
/usr/bin/python3 -c 'import struct,sys; from pathlib import Path; h=Path(sys.argv[1]).read_bytes()[:64]; assert h[:4]==b"\x7fELF" and struct.unpack_from("<H",h,18)[0]==183' "$exe"
time timeout --signal=INT --kill-after=120s 15m "$exe" "$src/Vocabulary/ORBvoc.txt" settings.yaml dataset "$root/datasets/rgbd_dataset_freiburg1_xyz" "$run" 0 > slam.log 2>&1
/usr/bin/python3 "$root/evaluate_tum.py" "$run" "$root/datasets/rgbd_dataset_freiburg1_xyz" > evaluation.stdout
/usr/bin/python3 - <<'PY'
import json
from pathlib import Path
s=json.loads(Path('summary.json').read_text());e=json.loads(Path('evaluation.json').read_text())
assert s['frames']==798,s
assert e['passed'],e
assert Path('atlas.osa').stat().st_size>10000
rows=[json.loads(line) for line in Path('poses.jsonl').open()]
assert len(rows)==798
import math
assert all(math.isfinite(v) for r in rows for v in r['position']+r['quaternion_xyzw'])
assert all(rows[i]['timestamp']<rows[i+1]['timestamp'] for i in range(797))
latencies=sorted(r['tracking_ms'] for r in rows)
e['tracking_p50_ms']=latencies[len(latencies)//2]
e['tracking_p95_ms']=latencies[int(len(latencies)*.95)]
e['processing_fps']=s['frames']/s['elapsed_seconds']
e['dataset_frames_verified']=len(rows)
Path('evaluation.json').write_text(json.dumps(e,indent=2))
print(json.dumps(e,indent=2))
PY
printf 'MI6_ORB_SELFTEST_PASS\n'
