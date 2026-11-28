from pathlib import Path
import subprocess,os,time,sys
root=Path.home()/'vslam';src=root/'src/ORB_SLAM3-clang';run=root/'runs'/time.strftime('debug-stop-%Y%m%d-%H%M%S');run.mkdir()
(run/'settings.yaml').write_text((src/'Examples/Monocular/TUM1.yaml').read_text()+'\nSystem.SaveAtlasToFile: "atlas"\n')
(root/'debug-latest').unlink(missing_ok=True);(root/'debug-latest').symlink_to(run)
env=os.environ.copy();env['LD_LIBRARY_PATH']=':'.join(str(x) for x in [root/'local/lib',src/'lib',src/'Thirdparty/DBoW2/lib',src/'Thirdparty/g2o/lib'])
args=['timeout','600','gdb','-q','-batch','-ex','set pagination off','-ex','set print thread-events off','-ex','run','-ex','thread apply all bt 12','--args',str(root/'clang-bin/mi6_mono'),str(src/'Vocabulary/ORBvoc.txt'),str(run/'settings.yaml'),'dataset',str(root/'datasets/rgbd_dataset_freiburg1_xyz'),str(run),sys.argv[1] if len(sys.argv)>1 else '60']
with (run/'gdb.log').open('w') as log:r=subprocess.run(args,cwd=run,env=env,stdout=log,stderr=subprocess.STDOUT)
print('debug exit',r.returncode,run)
