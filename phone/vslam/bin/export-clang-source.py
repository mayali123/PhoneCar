from pathlib import Path
import tarfile,sys,gzip
src=Path.home()/'vslam/src/ORB_SLAM3-clang'
with gzip.GzipFile(fileobj=sys.stdout.buffer,mode='wb',compresslevel=1) as compressed, tarfile.open(fileobj=compressed,mode='w|') as tar:
 for p in src.rglob('*'):
  if not p.is_file() or any(x in p.parts for x in ['build','.git','lib']):continue
  if p.suffix in ['.cc','.cpp','.c','.h','.hpp','.hh','.hxx','.in','.cmake','.yaml','.md','.sh'] or p.name=='CMakeLists.txt' or p.name.upper().startswith(('LICENSE','COPYING')) or (p.suffix=='.txt' and p.stat().st_size<65536) or p.name=='ORBvoc.txt.tar.gz':
   tar.add(p,arcname=str(Path('ORB_SLAM3-clang')/p.relative_to(src)))
