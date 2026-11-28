"""Reload the real saved test atlas; no input frames and no physical SLAM claim."""
from pathlib import Path
import os,subprocess,json,time
root=Path.home()/'vslam';previous=(root/'selftest-latest').resolve();src=Path((previous/'source.txt').read_text().strip());exe=root/'clang-bin/mi6_mono'
assert json.loads((previous/'evaluation.json').read_text())['passed']
run=root/'runs'/time.strftime('atlas-load-%Y%m%d-%H%M%S');run.mkdir();data=run/'empty-input';data.mkdir();(data/'rgb.txt').write_text('# No frames: archive load/stop smoke test only\n')
relative=os.path.relpath(previous/'atlas',run)
(run/'settings.yaml').write_text((src/'Examples/Monocular/TUM1.yaml').read_text()+'\nSystem.LoadAtlasFromFile: "'+relative+'"\n')
env=os.environ.copy();env['LD_LIBRARY_PATH']=':'.join(str(p) for p in [root/'local/lib',src/'lib',src/'Thirdparty/DBoW2/lib',src/'Thirdparty/g2o/lib'])
with (run/'load.log').open('w') as log:
 result=subprocess.run([str(exe),str(src/'Vocabulary/ORBvoc.txt'),str(run/'settings.yaml'),'dataset',str(data),str(run),'0'],cwd=run,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=180)
text=(run/'load.log').read_text();summary=json.loads((run/'summary.json').read_text())
passed=result.returncode==4 and summary['frames']==0 and 'End to load the save binary file' in text and 'Error to load the file' not in text
report={'test':'real saved atlas deserialize and clean shutdown; no frame tracking in this test','input_atlas':str(previous/'atlas.osa'),'run':str(run),'returncode':result.returncode,'expected_empty_input_returncode':4,'passed':passed}
(root/'logs/atlas-load-selftest.json').write_text(json.dumps(report,indent=2));print(json.dumps(report));assert passed
