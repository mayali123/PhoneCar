import argparse,pathlib,json,sqlite3,math,hashlib,statistics
from rclpy.serialization import deserialize_message
from sensor_msgs.msg import Imu,LaserScan
from nav_msgs.msg import Odometry

p=argparse.ArgumentParser();p.add_argument('bag',type=pathlib.Path);p.add_argument('out',type=pathlib.Path);a=p.parse_args()
assert a.bag.is_dir() and (a.bag/'metadata.yaml').is_file();a.out.mkdir(parents=True,exist_ok=True)
data={'scan':[],'imu':[],'odom':[]};summary={};sources={}
def stamp(m):return m.header.stamp.sec*10**9+m.header.stamp.nanosec
def vec(v):return [v.x,v.y,v.z]
def quat(q):return [q.x,q.y,q.z,q.w]
def yaw(q):return math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z))
for db in sorted(a.bag.glob('*.db3')):
    sources[db.name]={'bytes':db.stat().st_size,'sha256':hashlib.sha256(db.read_bytes()).hexdigest()}
    c=sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True)
    assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    for topic,typ,key in [('/scan',LaserScan,'scan'),('/imu',Imu,'imu'),('/odom',Odometry,'odom')]:
        for received,blob in c.execute('SELECT messages.timestamp,messages.data FROM messages JOIN topics ON messages.topic_id=topics.id WHERE topics.name=? ORDER BY messages.id',(topic,)):
            m=deserialize_message(blob,typ);r={'t_ns':stamp(m),'received_ns':received,'frame':m.header.frame_id}
            if key=='scan':r.update(ranges=[float(x) if math.isfinite(x) else None for x in m.ranges],angle_min=m.angle_min,angle_increment=m.angle_increment,scan_time=m.scan_time,time_increment=m.time_increment,range_min=m.range_min,range_max=m.range_max)
            elif key=='imu':r.update(a=vec(m.linear_acceleration),g=vec(m.angular_velocity),q=quat(m.orientation))
            else:r.update(x=m.pose.pose.position.x,y=m.pose.pose.position.y,z=m.pose.pose.position.z,yaw=yaw(m.pose.pose.orientation),q=quat(m.pose.pose.orientation),linear=vec(m.twist.twist.linear),angular=vec(m.twist.twist.angular),child_frame=m.child_frame_id)
            data[key].append(r)
for key,rows in data.items():
    assert rows,key+' absent'
    dt=[(q['t_ns']-p['t_ns'])/1e9 for p,q in zip(rows,rows[1:])]
    ages=[(r['received_ns']-r['t_ns'])/1e9 for r in rows]
    summary[key]={'count':len(rows),'duration_s':(rows[-1]['t_ns']-rows[0]['t_ns'])/1e9,'mean_hz':1/statistics.mean(dt),'maximum_gap_s':max(dt),'timestamp_backsteps_or_repeats':sum(t<=0 for t in dt),'frames':sorted({r['frame'] for r in rows}),'receipt_minus_header_s':{'min':min(ages),'max':max(ages),'median':statistics.median(ages)}}
odom=data['odom'];first,last=odom[0],odom[-1]
summary['motion']={'wheel_distance_m':sum(math.hypot(q['x']-p['x'],q['y']-p['y']) for p,q in zip(odom,odom[1:])),
                   'wheel_endpoint_distance_m':math.hypot(last['x']-first['x'],last['y']-first['y']),
                   'wheel_endpoint_heading_deg':math.degrees(math.atan2(math.sin(last['yaw']-first['yaw']),math.cos(last['yaw']-first['yaw']))),
                   'max_linear_mps':max(abs(r['linear'][0]) for r in odom),'max_yaw_rate_rps':max(abs(r['angular'][2]) for r in odom)}
summary['imu']['mean_acceleration_norm']=statistics.mean(math.sqrt(sum(v*v for v in r['a'])) for r in data['imu'])
summary['scan']['ray_counts']=sorted({len(r['ranges']) for r in data['scan']})
summary['source_files']=sources;summary['sqlite_integrity']='ok'
(a.out/'DECODED.json').write_text(json.dumps(data,separators=(',',':'))+'\n')
(a.out/'INPUT_QUALITY.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2),flush=True)
