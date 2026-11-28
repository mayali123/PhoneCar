#!/usr/bin/env python3
"""Stream selected Mi6 robotics application content and hashes to a private tar.

Run on the PHONE, e.g. ssh sagit@PHONE python3 - < export-phone.py > capture.tar.gz
Never sends motion commands or changes services. This is an application-file
capture, NOT a consistent whole-system block snapshot. Live logs, maps, bags,
private pictures, shell/SSH/browser/network credentials are not selected.
"""
import datetime
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

SKIP = {'.git','__pycache__','.pytest_cache','build','install','log','logs','run','runs',
        'backups','evidence','validation','.cache','.venv','venv','node_modules',
        'datasets','leap_mapping_runs','checks','Examples_old'}
SUFFIXES = {'.py','.sh','.c','.cc','.cpp','.cxx','.h','.hh','.hpp','.hxx','.in','.cmake',
            '.lua','.rviz','.urdf','.xacro','.xml','.yaml','.yml','.json','.toml','.cfg',
            '.ini','.conf','.service','.rules','.desktop','.md','.txt','.html','.js',
            '.css','.svg','.png','.ico','.patch','.bzl','.bazel','.proto','.rst',
            '.ts','.msg','.srv','.action','.map','.dec','.fdf','.dsc'}
NAMES = {'CMakeLists.txt','Makefile','Dockerfile','.gitignore','COLCON_IGNORE',
         'carctl','mi6-imu','mi6-imu-monitor','mi6-leap-serial-monitor','mi6-camera-drivers',
         'leap-ap','rosdepc','WORKSPACE','BUILD','BUILD.bazel','package.xml','setup.cfg'}


def ignored(name):
    return (name in SKIP or name.endswith('.egg-info') or name.startswith(('before-','source-before-','disabled-'))
            or '.before-' in name or '.original' in name)


def collect():
    assert b'xiaomi,sagit' in Path('/sys/firmware/devicetree/base/compatible').read_bytes().split(b'\0')
    h=Path('/home/sagit'); assert Path.home()==h, 'Run as sagit, not root'
    files={}; omitted=[]
    def add(p,arc,category='source',force=False):
        if not p.exists() and not p.is_symlink(): return
        if p.is_symlink():
            files[arc]=(p,'link');return
        if not p.is_file():return
        if any(s in p.name.lower()for s in ['password','credentials','authorized_keys','known_hosts','id_rsa','id_ed25519']):
            omitted.append({'path':str(p),'reason':'credential filename'});return
        if not force and not(p.suffix in SUFFIXES or p.name in NAMES or p.name.upper().startswith(('LICENSE','COPYING','NOTICE','AUTHORS')) or p.parent.name=='resource'):
            return
        # Session output and obsolete copies are not source/configuration.
        if p.name=='ORBvoc.txt':return
        if p.name in {'SESSION.json','status.json','summary.json','installed.json','dataset-files.json'} or p.suffix in {'.log','.csv','.db3','.mcap','.pgm','.pbstream','.osa'}:return
        files[arc]=(p,category)
    def tree(root,arc,category='source',force=False):
        if not root.exists():return
        for folder,dirs,names in os.walk(root,followlinks=False):
            dirs[:]=sorted(n for n in dirs if not ignored(n) and not(Path(folder)/n).is_symlink())
            for name in sorted(names):
                if ignored(name):continue
                p=Path(folder)/name
                add(p,str(Path(arc)/p.relative_to(root)),category,force)
    tree(h/'leap_bridge_ws','home/leap_bridge_ws')
    tree(h/'leap_bag_tools','home/leap_bag_tools')
    tree(h/'ws_carto/src','home/ws_carto/src')
    tree(h/'ws_carto/leap_live_mapping','home/ws_carto/leap_live_mapping')
    tree(h/'mi6_rviz_controls/src','home/mi6_rviz_controls/src')
    tree(h/'mi6_rviz_controls/install','runtime/mi6_rviz_controls/install','runtime',True)
    for p in (h/'vslam').iterdir():
        if p.is_file() and not p.is_symlink():add(p,'home/vslam/'+p.name)
    for name in ['bin','config']:
        tree(h/'vslam'/name,'home/vslam/'+name)
    active=h/'vslam/active-project'
    assert active.is_symlink() and active.resolve()==h/'vslam/src/ORB_SLAM3-clang', 'Re-audit unexpected active ORB source'
    tree(active.resolve(),'home/vslam/src/ORB_SLAM3-clang')
    tree(h/'vslam/src/Pangolin','home/vslam/src/Pangolin')
    vocab=active.resolve()/'Vocabulary/ORBvoc.txt.tar.gz'
    add(vocab,'assets/ORBvoc.txt.tar.gz','asset',True)
    tree(h/'vslam/local','runtime/vslam/local','runtime',True)
    tree(h/'vslam/clang-bin','runtime/vslam/clang-bin','runtime',True)
    for lib in ['lib','Thirdparty/DBoW2/lib','Thirdparty/g2o/lib']:
        tree(active.resolve()/lib,'runtime/vslam/ORB_SLAM3-clang/'+lib,'runtime',True)
    for p in (h/'vslam/bin').iterdir():
        if p.is_file() and not p.is_symlink() and not p.suffix:add(p,'runtime/vslam/bin/'+p.name,'runtime',True)
    for p in (h/'.local/lib/mi6-rviz').iterdir():
        if p.is_file():add(p,'home/.local/lib/mi6-rviz/'+p.name,'runtime'if p.suffix=='.so'else'source',True)
    tree(h/'.local/lib/mi6-camera','home/.local/lib/mi6-camera')
    for name in ['mi6-imu','mi6-camera']:
        tree(Path('/usr/local/lib')/name,'system/usr/local/lib/'+name)
        tree(Path('/usr/local/share')/name,'system/usr/local/share/'+name)
    user_src=Path('/usr/local/src/mi6-imu')
    if user_src.exists():
        for p in user_src.rglob('*'):
            if 'driver' not in p.relative_to(user_src).parts and p.name!='BUILD.json':
                add(p,'system'+str(p))
    for p in [Path('/usr/local/lib/mi6-imu/sns-reg'),Path('/usr/local/lib/mi6-camera/mi6-camera-capture')]:
        add(p,'system'+str(p),'runtime',True)
    for folder,names in {
        '/usr/local/bin':['mi6-imu','mi6-imu-monitor','mi6-leap-serial-monitor','rosdepc'],
        '/usr/local/sbin':['mi6-camera-drivers','leap-ap'],
        '/etc/systemd/system':['leap-ap.service','leap-serial.service','leap-web.service','mi6-imu.service','mi6-sensor-registry.service','mi6-camera-drivers.service'],
        '/etc/udev/rules.d':['61-mi6-imu.rules'],
        '/etc/modprobe.d':['mi6-usb-otg.conf'],
    }.items():
        for name in names:add(Path(folder)/name,'system'+folder+'/'+name,force=True)
    for folder in [h/'.local/share/applications',Path('/usr/local/share/applications'),Path('/usr/share/applications')]:
        if folder.is_dir():
            for p in folder.glob('*.desktop'):
                # Only the app launchers, never scan browser/user content.
                if any(s in p.read_text(errors='replace').lower()for s in ['rviz','mi6-imu','mi6-camera','vslam','leap_']):
                    arc=('home/'+str(p.relative_to(h)))if p.is_relative_to(h)else'system'+str(p)
                    add(p,arc)
    return files,omitted


def main():
    files,omitted=collect();records={}
    manifest={'created_at':datetime.datetime.now().astimezone().isoformat(),
              'scope':'Selected active application source/config/runtime; no motion/service changes; not a full phone snapshot',
              'kernel':os.uname().release,'boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
              'excluded':['SSH/shell/browser/network credentials','maps/rosbags/photos/recordings','build caches/logs','inactive ORB/H264 experiments'],
              'omitted':omitted,'files':records}
    # Buffer metadata only. Stream actual content, then rehash sources to reject
    # a changing application source capture. Redirect output to a PRIVATE file.
    with gzip.GzipFile(fileobj=sys.stdout.buffer,mode='wb',compresslevel=2,mtime=0)as zipped:
        with tarfile.open(fileobj=zipped,mode='w|')as archive:
            for arc,(p,category)in sorted(files.items()):
                st=p.lstat(); info=archive.gettarinfo(str(p),arc)
                if p.is_symlink():
                    records[arc]={'phone_path':str(p),'category':category,'symlink':os.readlink(p),'mode':st.st_mode&0o777}
                    archive.addfile(info);continue
                data=p.read_bytes();after=p.stat()
                assert (st.st_ino,st.st_size,st.st_mtime_ns)==(after.st_ino,after.st_size,after.st_mtime_ns),str(p)+' changed while read'
                records[arc]={'phone_path':str(p),'category':category,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),'mode':st.st_mode&0o777}
                info.size=len(data);archive.addfile(info,io.BytesIO(data))
            changed=[]
            for arc,(p,_)in sorted(files.items()):
                r=records[arc]
                if 'symlink'in r:
                    if not p.is_symlink()or os.readlink(p)!=r['symlink']:changed.append(arc)
                elif hashlib.sha256(p.read_bytes()).hexdigest()!=r['sha256']:changed.append(arc)
            assert not changed,'Sources changed; discard capture: '+repr(changed)
            packages=subprocess.check_output(['dpkg-query','-W','-f','${binary:Package}\t${Version}\t${Architecture}\n'])
            info=tarfile.TarInfo('metadata/packages.tsv');info.size=len(packages);info.mode=0o600;archive.addfile(info,io.BytesIO(packages))
            records['metadata/packages.tsv']={'category':'metadata','bytes':len(packages),'sha256':hashlib.sha256(packages).hexdigest(),'mode':0o600}
            manifest['source_rehash_passed']=True
            data=(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode();info=tarfile.TarInfo('CAPTURE.json');info.size=len(data);info.mode=0o600;archive.addfile(info,io.BytesIO(data))


if __name__=='__main__':main()
