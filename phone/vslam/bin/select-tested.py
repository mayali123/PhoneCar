from pathlib import Path
import hashlib,json,os,subprocess,time,shutil
root=Path.home()/'vslam';run=(root/'selftest-latest').resolve()
assert run.is_relative_to(root/'runs')
r=json.loads((run/'evaluation.json').read_text());assert r['passed'] and r['frames']==798 and r['dataset_frames_verified']==798
src=Path((run/'source.txt').read_text().strip());assert src==root/'src/ORB_SLAM3-clang'
components={}
for line in (run/'components.sha256').read_text().splitlines():
 sha,name=line.split('  ',1);p=Path(name);assert p.is_relative_to(root)
 assert hashlib.sha256(p.read_bytes()).hexdigest()==sha,('tested component changed',str(p))
 components[str(p)]=sha
state=subprocess.run(['systemctl','--user','is-active','mi6-orbslam3.service'],capture_output=True,text=True).stdout.strip();assert state!='active','Save/stop the live run before switching components'
exe=root/'clang-bin/mi6_mono';assert str(exe) in components
back=root/'backups'/time.strftime('before-tested-install-%Y%m%d-%H%M%S')
for name,target in [('active-project',src),('bin/mi6_mono',exe)]:
 p=root/name
 if p.exists() or p.is_symlink():
  back.mkdir(parents=True,exist_ok=True);b=back/Path(name).name
  if p.is_symlink():b.symlink_to(os.readlink(p))
  else:shutil.copy2(p,b)
 tmp=p.with_name(p.name+'.selected.tmp');tmp.unlink(missing_ok=True);tmp.symlink_to(target);os.replace(tmp,p)
report={'source':str(src),'executable':str(exe),'verified_run':str(run),'components':components,'evaluation':r,'compiler':subprocess.check_output(['clang++-14','--version'],text=True).splitlines()[0],'selected_at':time.strftime('%Y-%m-%dT%H:%M:%S%z')}
(root/'installed.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
