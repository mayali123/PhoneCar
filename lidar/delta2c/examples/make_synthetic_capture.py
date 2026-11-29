#!/usr/bin/env python3
"""Generate explicitly synthetic DELTA 2C frames, never a hardware measurement."""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from delta2c_demo_stream import make_scan


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--scans', type=int, default=20)
    args = ap.parse_args()
    if not 1 <= args.scans <= 1000:
        ap.error('--scans must be between 1 and 1000')
    args.out.mkdir(parents=True, exist_ok=False)
    digest = hashlib.sha256()
    size = 0
    with (args.out/'raw.bin').open('xb') as f:
        for index in range(args.scans):
            points = make_scan(index+1, index/7.3, angle_offset=.5)['points']
            for start in range(0, 360, 10):
                payload = bytes([146])+bytes(2)+(start*100).to_bytes(2, 'big')+(((start+10)*100)%36000).to_bytes(2, 'big')
                for pt in points[start:start+10]:
                    payload += bytes([pt[2]])+round(pt[3]*4000).to_bytes(2, 'big')
                frame = b'\xaa'+(8+len(payload)).to_bytes(2, 'big')+bytes([0x13, 0x61, 0xad])+len(payload).to_bytes(2, 'big')+payload
                frame += (sum(frame)&65535).to_bytes(2, 'big')
                f.write(frame)
                digest.update(frame)
                size += len(frame)
    metadata = {'data_source': 'synthetic_demo', 'is_hardware_measurement': False,
                'generated_at': dt.datetime.now(dt.timezone.utc).isoformat(),
                'total_bytes': size, 'raw_sha256': digest.hexdigest(), 'duration_seconds': None,
                'synthetic_scans': args.scans, 'synthetic_duration_seconds': args.scans/7.3,
                'description': 'Synthetic rectangle and moving circle, 0x13 AD; no serial or hardware used'}
    (args.out/'metadata.json').write_text(json.dumps(metadata, indent=2))
    print(json.dumps(metadata, indent=2))


if __name__ == '__main__':
    main()
