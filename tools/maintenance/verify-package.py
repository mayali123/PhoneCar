#!/usr/bin/env python3
"""Verify this delivery baseline, including ignored offline assets and symlinks."""
from pathlib import Path
import hashlib,json,sys
base=Path(__file__).resolve().parents[2]
r=json.loads((base/'MANIFEST.json').read_text())
errors=[]
for name,entry in r['files'].items():
 p=base/name
 if Path(name).is_absolute()or '..'in Path(name).parts:raise SystemExit('Unsafe manifest path')
 if entry.get('type')=='symlink':
  if not p.is_symlink()or str(p.readlink())!=entry['target']:errors.append(name)
 elif not p.is_file()or p.is_symlink()or hashlib.sha256(p.read_bytes()).hexdigest()!=entry['sha256']:
  errors.append(name)
if errors:
 print('Baseline differs or files missing:',*errors,sep='\n');sys.exit(1)
print('Verified %d files/links, including offline assets and runtime archives.'%len(r['files']))
