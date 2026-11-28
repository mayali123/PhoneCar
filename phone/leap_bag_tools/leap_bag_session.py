#!/usr/bin/env python3
"""Record LEAP telemetry only; never publishes robot commands or replays bags."""
import argparse,datetime,json,os,pathlib,signal,sqlite3,subprocess,sys,time

ROOT=pathlib.Path.home()/'rosbags'
TOPICS=['/scan','/imu','/odom','/tf','/tf_static','/diagnostics','/battery_state','/leap/control_status']
def write(path,data):
    temp=path.with_suffix('.new');temp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n');temp.replace(path)
def alive(pid):
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False
def latest():
    p=ROOT/'latest-leap-session';assert p.is_symlink(),'No recording session'
    s=p.resolve();assert s.parent==ROOT
    return s
def supervise(session,maximum):
    info=json.loads((session/'session.json').read_text())
    cmd=['/opt/ros/humble/bin/ros2','bag','record','-s','sqlite3','-o',str(session/'bag'),
         '--storage-preset-profile','resilient','--max-cache-size','0',
         '--qos-profile-overrides-path',str(session/'qos.yaml'),*TOPICS]
    import shlex
    command='source /opt/ros/humble/setup.bash; exec '+shlex.join(cmd)
    env={**os.environ,'ROS_LOCALHOST_ONLY':'1','ROS_DOMAIN_ID':'0','PYTHONUNBUFFERED':'1'}
    with (session/'recorder.log').open('x') as log:
        proc=subprocess.Popen(['bash','-lc',command],env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        info.update(supervisor_pid=os.getpid(),recorder_pid=proc.pid,state='recording');write(session/'session.json',info)
        started=time.monotonic();reason='recorder_exited'
        while proc.poll() is None:
            if (session/'STOP').exists():reason='user_requested_stop';break
            if time.monotonic()-started>=maximum:reason='maximum_duration';break
            if __import__('shutil').disk_usage(session).free<1024**3:reason='disk_space_below_1GiB';break
            time.sleep(.5)
        if proc.poll() is None:
            os.killpg(proc.pid,signal.SIGINT)
            try:proc.wait(timeout=40)
            except subprocess.TimeoutExpired:
                info['stop_timeout']=True;os.killpg(proc.pid,signal.SIGTERM);proc.wait(timeout=10)
        info.update(state='stopped',stop_reason=reason,returncode=proc.returncode,
                    stopped_at=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),
                    elapsed_seconds=round(time.monotonic()-started,2),metadata_present=(session/'bag/metadata.yaml').is_file())
        write(session/'session.json',info)
def start(maximum):
    ROOT.mkdir(mode=0o700,exist_ok=True)
    link=ROOT/'latest-leap-session'
    if link.is_symlink():
        prior=json.loads((latest()/'session.json').read_text())
        assert prior.get('state')!='recording' or not alive(prior['supervisor_pid']),'Recording already active'
    now=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    session=ROOT/now.strftime('leap-%Y%m%d-%H%M%S');session.mkdir(mode=0o700)
    (session/'qos.yaml').write_text('''/scan:
  history: keep_last
  depth: 200
  reliability: best_effort
  durability: volatile
/imu:
  history: keep_last
  depth: 500
  reliability: best_effort
  durability: volatile
/tf_static:
  history: keep_all
  reliability: reliable
  durability: transient_local
''')
    write(session/'session.json',{'state':'starting','started_at':now.isoformat(),'topics':TOPICS,'maximum_seconds':maximum,'bag_path':str(session/'bag'),'motion_commands_sent':False})
    if link.is_symlink():link.unlink()
    else:assert not link.exists()
    link.symlink_to(session.name)
    with (session/'supervisor.log').open('x') as f:
        subprocess.Popen([sys.executable,str(pathlib.Path(__file__).resolve()),'_supervise',str(session),'--max-seconds',str(maximum)],stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True,close_fds=True)
    print(json.dumps({'session':str(session),'maximum_seconds':maximum}))
def status(session):
    info=json.loads((session/'session.json').read_text());info['session']=str(session)
    info['supervisor_alive']=alive(info['supervisor_pid']) if info.get('supervisor_pid') else None
    counts={};bounds=[]
    for db in (session/'bag').glob('*.db3'):
        with sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True,timeout=2) as conn:
            for name,count in conn.execute('SELECT topics.name,COUNT(messages.id) FROM topics LEFT JOIN messages ON messages.topic_id=topics.id GROUP BY topics.id'):
                counts[name]=counts.get(name,0)+count
            bounds.append(conn.execute('SELECT MIN(timestamp),MAX(timestamp) FROM messages').fetchone())
    times=[t for row in bounds for t in row if t is not None]
    info.update(message_counts=counts,recorded_duration_seconds=(max(times)-min(times))/1e9 if times else 0,
                db_bytes=sum(p.stat().st_size for p in (session/'bag').glob('*') if p.is_file()))
    print(json.dumps(info,ensure_ascii=False,indent=2))
if __name__=='__main__':
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['start','status','stop','_supervise']);p.add_argument('session',nargs='?');p.add_argument('--max-seconds',type=int,default=900);a=p.parse_args()
    assert 10<=a.max_seconds<=3600
    if a.action=='start':start(a.max_seconds)
    elif a.action=='_supervise':supervise(pathlib.Path(a.session),a.max_seconds)
    else:
        session=latest()
        if a.action=='stop':(session/'STOP').touch()
        status(session)
