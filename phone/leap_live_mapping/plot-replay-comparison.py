from pathlib import Path
import json,sys,sqlite3,math
import numpy as np
from PIL import Image
import yaml
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from rclpy.serialization import deserialize_message
from sensor_msgs.msg import LaserScan
from tf2_msgs.msg import TFMessage
sys.path.insert(0,str(Path.home()/'ws_carto/leap_live_mapping'))
from replay_alignment import Poses,corrections,compose,rotate
from pbstream_trajectory import read_trajectory
from importlib.util import spec_from_file_location,module_from_spec
s=spec_from_file_location('replay',Path.home()/'ws_carto/leap_live_mapping/replay-display-test.py');r=module_from_spec(s);s.loader.exec_module(r)
run=(Path.home()/'ws_carto/leap_live_mapping/latest').resolve();state=Path.home()/'.local/state/mi6-rviz-remote'
eval=json.loads((state/'alignment-evaluation.json').read_text());row=max(eval['per_scan'],key=lambda x:x['historical_median_m']-x['final_median_m']);t=row['t_ns']
odom,static,mount=r.load_geometry(run/'bag/bag_0.db3');correction=corrections(read_trajectory(run/'map.pbstream'),odom,mount);odom=Poses(odom)
laser=r.transform_pose(next(x for x in static if x.header.frame_id=='base_link' and x.child_frame_id=='laser_frame'))
c=sqlite3.connect('file:'+str(run/'bag/bag_0.db3')+'?mode=ro',uri=True);topics={n:i for i,n in c.execute('select id,name from topics')}
old={};scan=None
for (b,) in c.execute('select data from messages where topic_id=? order by timestamp',(topics['/tf'],)):
 for tf in deserialize_message(b,TFMessage).transforms:
  if (tf.header.frame_id,tf.child_frame_id)==('map','odom'):old[tf.header.stamp.sec*10**9+tf.header.stamp.nanosec]=r.transform_pose(tf)
for (b,) in c.execute('select data from messages where topic_id=?',(topics['/scan'],)):
 m=deserialize_message(b,LaserScan)
 if m.header.stamp.sec*10**9+m.header.stamp.nanosec==t:scan=m;break
assert scan is not None
old=Poses(list(old.items()));ranges=np.asarray(scan.ranges);a=scan.angle_min+np.arange(len(ranges))*scan.angle_increment
good=np.isfinite(ranges)&(ranges>=.1)&(ranges<=5.5)
points=np.stack((ranges[good]*np.cos(a[good]),ranges[good]*np.sin(a[good]),np.zeros(good.sum())),axis=1)
cfg=yaml.safe_load((run/'map.yaml').read_text());assert cfg['origin'][2]==0
im=np.asarray(Image.open(run/'map.pgm').convert('L'));ox,oy=cfg['origin'][:2];res=cfg['resolution'];extent=(ox,ox+im.shape[1]*res,oy,oy+im.shape[0]*res)
fig,axes=plt.subplots(1,2,figsize=(10,6),sharex=True,sharey=True)
for ax,tf,title,color in zip(axes,[old.at(t),correction.at(t)],['Before: historical online TF + final map','After: final trajectory + final map'],['red','blue']):
 v,q=compose(tf,compose(odom.at(t),laser));rot=np.array([rotate(q,e) for e in [(1.,0.,0.),(0.,1.,0.),(0.,0.,1.)]]);world=points@rot+np.asarray(v)
 ax.imshow(im,cmap='gray',vmin=0,vmax=255,extent=extent,origin='upper');ax.scatter(world[:,0],world[:,1],s=3,c=color);ax.plot(v[0],v[1],'g+',markersize=10);ax.set_title(title,fontsize=10);ax.set_xlabel('map X (m)');ax.set_aspect('equal');ax.set_xlim(extent[:2]);ax.set_ylim(extent[2:])
axes[0].set_ylabel('map Y (m)');fig.suptitle('Same raw LiDAR scan, same final map; only replay coordinate transforms differ')
fig.text(.5,.02,'Selected worst improvement frame, timestamp '+str(t)+' ns. In-sample consistency, not ground-truth accuracy.',ha='center',fontsize=8)
fig.tight_layout(rect=(0,.04,1,.94));fig.savefig(state/'replay-comparison.png',dpi=140);print(json.dumps(row))
