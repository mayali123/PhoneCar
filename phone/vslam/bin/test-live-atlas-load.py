from pathlib import Path
import json,subprocess,os,time,re,numpy as np
root=Path.home()/'vslam';previous=(root/'latest').resolve();summary=json.loads((previous/'summary.json').read_text());assert summary['live'] and summary['tracked_frames']>=30
src=(root/'active-project').resolve();run=root/'runs'/time.strftime('live-atlas-load-%Y%m%d-%H%M%S');run.mkdir();empty=run/'empty-input';empty.mkdir();(empty/'rgb.txt').write_text('# Empty input: actual saved camera map load test\n')
s=re.sub(r'^System.SaveAtlasToFile:.*$','',(previous/'camera.yaml').read_text(),flags=re.M)
s+='\nSystem.LoadAtlasFromFile: "'+os.path.relpath(previous/'atlas',run)+'"\n';(run/'settings.yaml').write_text(s)
env=os.environ.copy();env['LD_LIBRARY_PATH']=':'.join(str(p) for p in [root/'local/lib',src/'lib',src/'Thirdparty/DBoW2/lib',src/'Thirdparty/g2o/lib'])
with (run/'load.log').open('w') as log:
 p=subprocess.run([str(root/'bin/atlas-inspect'),str(src/'Vocabulary/ORBvoc.txt'),str(run/'settings.yaml'),str(run/'loaded-keyframes-euroc.txt')],cwd=run,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=180)
a=np.loadtxt(previous/'KeyFrameTrajectory.txt',ndmin=2);b=np.loadtxt(run/'loaded-keyframes-euroc.txt',ndmin=2);b[:,0]/=1e9
text=(run/'load.log').read_text();passed=p.returncode==0 and 'End to load the save binary file' in text and a.shape==b.shape and a.shape[0]>=2 and np.isfinite(b).all() and np.allclose(a,b,rtol=0,atol=1e-6)
r={'test':'actual camera atlas deserialize, shutdown and keyframe trajectory preservation','input_run':str(previous),'load_run':str(run),'returncode':p.returncode,'expected_inspector_returncode':0,'saved_keyframes':len(a),'loaded_keyframes':len(b),'trajectory_equal_tolerance':1e-6,'export_scope':'largest retained map, not the new empty map created on atlas load','passed':bool(passed)}
(root/'logs/live-atlas-load.json').write_text(json.dumps(r,indent=2));print(json.dumps(r));assert passed
