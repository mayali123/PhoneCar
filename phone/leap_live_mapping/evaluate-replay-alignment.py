"""Map consistency only, not independent ground truth. Leaves raw bag unchanged."""
from pathlib import Path
import sys,json,sqlite3,math,hashlib
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree
import yaml
from rclpy.serialization import deserialize_message
from sensor_msgs.msg import LaserScan
from tf2_msgs.msg import TFMessage
sys.path.insert(0,str(Path.home()/'ws_carto/leap_live_mapping'))
from replay_alignment import Poses,corrections,compose,rotate,inverse
from pbstream_trajectory import read_trajectory
from importlib.util import spec_from_file_location,module_from_spec
s=spec_from_file_location('replay',Path.home()/'ws_carto/leap_live_mapping/replay-display-test.py');r=module_from_spec(s);s.loader.exec_module(r)
run=(Path.home()/'ws_carto/leap_live_mapping/latest').resolve();db=run/'bag/bag_0.db3'
before=hashlib.sha256(db.read_bytes()).hexdigest()
odom,static,mount=r.load_geometry(db)
c=corrections(read_trajectory(run/'map.pbstream'),odom,mount);odom=Poses(odom)
laser=r.transform_pose(next(t for t in static if t.child_frame_id=='laser_frame' and t.header.frame_id=='base_link'))
conn=sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True)
topics={n:i for i,n in conn.execute('select id,name from topics')}
online={}
for (b,) in conn.execute('select data from messages where topic_id=? order by timestamp',(topics['/tf'],)):
 for t in deserialize_message(b,TFMessage).transforms:
  if (t.header.frame_id,t.child_frame_id)==('map','odom'):
   online[t.header.stamp.sec*10**9+t.header.stamp.nanosec]=r.transform_pose(t)
online=Poses(list(online.items()))
cfg=yaml.safe_load((run/'map.yaml').read_text());im=np.asarray(Image.open(run/'map.pgm').convert('L'))
y,x=np.where(im<((1-cfg['occupied_thresh'])*255))
x=(x+.5)*cfg['resolution'];y=(im.shape[0]-y-.5)*cfg['resolution'];yaw=cfg['origin'][2]
wall=np.stack((cfg['origin'][0]+x*np.cos(yaw)-y*np.sin(yaw),cfg['origin'][1]+x*np.sin(yaw)+y*np.cos(yaw)),axis=1)
kdt=cKDTree(wall);errors={'historical':[],'final':[]};per=[]
for (b,) in conn.execute('select data from messages where topic_id=? order by timestamp',(topics['/scan'],)):
 scan=deserialize_message(b,LaserScan);t=scan.header.stamp.sec*10**9+scan.header.stamp.nanosec
 if not max(online.times[0],odom.times[0],c.times[0])<=t<=min(online.times[-1],odom.times[-1],c.times[-1]):continue
 rng=np.asarray(scan.ranges);angles=scan.angle_min+np.arange(len(rng))*scan.angle_increment
 good=np.isfinite(rng)&(rng>=max(.1,scan.range_min))&(rng<=min(5.5,scan.range_max))
 pts=np.stack((rng[good]*np.cos(angles[good]),rng[good]*np.sin(angles[good]),np.zeros(good.sum())),axis=1)
 if len(pts)<10:continue
 row={'t_ns':t}
 for name,correction in [('historical',online.at(t)),('final',c.at(t))]:
  pose=compose(correction,compose(odom.at(t),laser));q=pose[1]
  axes=np.array([rotate(q,v) for v in [(1.,0.,0.),(0.,1.,0.),(0.,0.,1.)]])
  world=pts@axes+np.array(pose[0]);dist,_=kdt.query(world[:,:2]);errors[name].extend(dist.tolist());row[name+'_median_m']=float(np.median(dist))
 per.append(row)
def summary(v):
 return {'point_count':len(v),'median_m':float(np.median(v)),'p95_m':float(np.quantile(v,.95)),'mean_capped_50cm_m':float(np.mean(np.minimum(v,.5))),'fraction_within_10cm':float(np.mean(np.asarray(v)<=.1))}
report={'scope':'In-sample scan-to-final-map consistency, not independent localization accuracy','scans_evaluated':len(per),'historical_map_with_online_tf':summary(errors['historical']),'final_map_with_final_trajectory_tf':summary(errors['final']),'per_scan':per,'raw_bag_sha256':before,'raw_bag_unchanged':before==hashlib.sha256(db.read_bytes()).hexdigest()}
assert report['raw_bag_unchanged']
out=Path.home()/'.local/state/mi6-rviz-remote/alignment-evaluation.json';out.write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k!='per_scan'},indent=2))
