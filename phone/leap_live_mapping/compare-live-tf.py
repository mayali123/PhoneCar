"""Replay live SLAM twice in isolated domain 86. No robot commands, no raw writes."""
import os,sys,subprocess,time,signal,json,math,sqlite3,hashlib,shutil
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
import rclpy
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import qos_profile_sensor_data,QoSProfile,DurabilityPolicy
from rclpy.time import Time
from rclpy.duration import Duration
from tf2_msgs.msg import TFMessage
from tf2_ros import Buffer,TransformException
from sensor_msgs.msg import LaserScan,PointCloud2
from rclpy.serialization import deserialize_message
sys.path.insert(0,str(Path.home()/'ws_carto/leap_live_mapping'))
from replay_alignment import compose,rotate
if os.environ.get('ROS_DOMAIN_ID')!='86' or os.environ.get('ROS_LOCALHOST_ONLY')!='1':raise SystemExit('Isolated domain86 required')
run=(Path.home()/'ws_carto/leap_live_mapping/latest').resolve()
root=Path.home()/'ws_carto/leap_live_mapping/validation'/time.strftime('live-tf-%Y%m%d-%H%M%S')
root.mkdir(parents=True,exist_ok=False)
bag=run/'bag/bag_0.db3';before=hashlib.sha256(bag.read_bytes()).hexdigest()
c=sqlite3.connect('file:'+str(bag)+'?mode=ro',uri=True)
tid=c.execute("select id from topics where name='/tf_static'").fetchone()[0]
statics=[]
for (b,) in c.execute('select data from messages where topic_id=?',(tid,)):statics.extend(deserialize_message(b,TFMessage).transforms)
c.close()

def pose(t):
 v,q=t.transform.translation,t.transform.rotation
 return ((v.x,v.y,v.z),(q.x,q.y,q.z,q.w))
def ns(h):return h.stamp.sec*10**9+h.stamp.nanosec
rclpy.init()
results=[]
class Monitor(Node):
 def __init__(self):
  super().__init__('leap_tf_consistency',parameter_overrides=[Parameter('use_sim_time',value=True)])
  self.buffer=Buffer(cache_time=Duration(seconds=20))
  self.tfpub=self.create_publisher(TFMessage,'/tf',100)
  self.staticpub=self.create_publisher(TFMessage,'/tf_static',QoSProfile(depth=1,durability=DurabilityPolicy.TRANSIENT_LOCAL))
  self.create_subscription(TFMessage,'/tf',self.tf,100)
  self.create_subscription(TFMessage,'/input/recorded_tf',self.recorded_tf,100)
  self.quantized = os.getenv('MI6_TF_QUANTIZE_ONLY')=='1'
  self.create_subscription(LaserScan,'/scan',self.scan,qos_profile_sensor_data)
  if self.quantized:
   from sensor_msgs.msg import Imu
   from nav_msgs.msg import Odometry
   self.sensor_pubs={name:self.create_publisher(kind,name,qos_profile_sensor_data if name!='/odom' else 10) for name,kind in [('/scan',LaserScan),('/imu',Imu),('/odom',Odometry)]}
   self.create_subscription(LaserScan,'/input/scan',lambda m:self.republish('/scan',m),qos_profile_sensor_data)
   self.create_subscription(Imu,'/input/imu',lambda m:self.republish('/imu',m),qos_profile_sensor_data)
   self.create_subscription(Odometry,'/input/odom',lambda m:self.republish('/odom',m),10)
  self.create_subscription(PointCloud2,'/scan_matched_points2',self.cloud,10)
  self.scans={};self.pending=[];self.scores=[];self.failed=0;self.received=0
  for t in statics:self.buffer.set_transform_static(t,'recorded_static')
  self.staticpub.publish(TFMessage(transforms=statics))
  self.create_timer(.5,self.static)
 def static(self):self.staticpub.publish(TFMessage(transforms=statics))
 def tf(self,m):
  for t in m.transforms:self.buffer.set_transform(t,'isolated_test')
 def republish(self,name,m):
  m.header.stamp.nanosec=(m.header.stamp.nanosec//100)*100
  self.sensor_pubs[name].publish(m)
 def recorded_tf(self,m):
  out=[t for t in m.transforms if (t.header.frame_id,t.child_frame_id)==('odom','base_link')]
  if self.quantized:
   for t in out:t.header.stamp.nanosec=(t.header.stamp.nanosec//100)*100
  if out:self.tfpub.publish(TFMessage(transforms=out))
 def scan(self,m):
  self.scans[ns(m.header)]=m
  # Keep bounded memory even if a malformed stream never yields clouds.
  if len(self.scans)>2000:self.scans.pop(min(self.scans))
 def cloud(self,m):
  self.received+=1
  self.pending.append((time.monotonic(),m))
 def process(self,force=False):
  keep=[]
  for wall,m in self.pending:
   if not force and time.monotonic()-wall<.3:keep.append((wall,m));continue
   t=ns(m.header)
   near=min(self.scans,key=lambda k:abs(k-t)) if self.scans else None
   if near is None or abs(near-t)>1000:self.failed+=1;continue
   scan=self.scans[near]
   try:tf=self.buffer.lookup_transform('map',scan.header.frame_id,Time(nanoseconds=near))
   except TransformException:self.failed+=1;continue
   if m.header.frame_id!='map':raise RuntimeError('Native cloud must be in map')
   offsets={f.name:f.offset for f in m.fields}
   dtype=np.dtype({'names':['x','y','z'],'formats':['<f4']*3,'offsets':[offsets[k] for k in ('x','y','z')],'itemsize':m.point_step})
   native=np.frombuffer(m.data,dtype=dtype,count=m.width*m.height)
   target=np.stack([native[k] for k in ('x','y')],axis=1)
   ranges=np.asarray(scan.ranges);angle=scan.angle_min+np.arange(len(ranges))*scan.angle_increment
   good=np.isfinite(ranges)&(ranges>=max(.1,scan.range_min))&(ranges<=min(5.5,scan.range_max))
   points=np.stack((ranges[good]*np.cos(angle[good]),ranges[good]*np.sin(angle[good]),np.zeros(good.sum())),axis=1)
   if len(target)<10 or len(points)<10:continue
   v,q=pose(tf);axes=np.array([rotate(q,e) for e in [(1.,0.,0.),(0.,1.,0.),(0.,0.,1.)]])
   world=points@axes+np.asarray(v)
   distance,_=cKDTree(target).query(world[:,:2])
   self.scores.append({'t_ns':near,'points':len(points),'median_m':float(np.median(distance)),'p95_m':float(np.quantile(distance,.95)),'mean_capped_50cm_m':float(np.minimum(distance,.5).mean())})
  self.pending=keep
for use_extrapolator in ((False,) if os.getenv("MI6_TF_QUANTIZE_ONLY")=="1" else (True,False)):
 d=root/('extrapolate' if use_extrapolator else 'synchronized');d.mkdir()
 lua=(run/'config.lua').read_text().replace('use_pose_extrapolator = true','use_pose_extrapolator = '+str(use_extrapolator).lower())
 (d/'config.lua').write_text(lua)
 n=Monitor();logs=[];children=[]
 try:
  prefix=Path(subprocess.check_output(['ros2','pkg','prefix','cartographer_ros'],text=True).strip())
  f=(d/'cartographer.log').open('w');logs.append(f)
  carto=subprocess.Popen([str(prefix/'lib/cartographer_ros/cartographer_node'),'-configuration_directory',str(d),'-configuration_basename','config.lua','--ros-args','-p','use_sim_time:=true'],stdout=f,stderr=subprocess.STDOUT)
  children.append(carto)
  # Let DDS discover IMU and scan subscriptions before sending the immutable bag.
  started=time.monotonic()
  while time.monotonic()-started<3:rclpy.spin_once(n,timeout_sec=.05)
  f=(d/'player.log').open('w');logs.append(f)
  player=subprocess.Popen(['ros2','bag','play',str(run/'bag'),'--clock','80','--rate','2','--disable-keyboard-controls','--topics','/scan','/imu','/odom','/tf','--remap','/tf:=/input/recorded_tf']+(['/scan:=/input/scan','/imu:=/input/imu','/odom:=/input/odom'] if n.quantized else []),stdout=f,stderr=subprocess.STDOUT)
  children.append(player);deadline=time.monotonic()+170
  while player.poll() is None:
   if carto.poll() is not None:raise RuntimeError('Cartographer failed: '+str(d))
   if time.monotonic()>deadline:raise RuntimeError('Replay deadline exceeded')
   rclpy.spin_once(n,timeout_sec=.01);n.process()
  if player.returncode:raise RuntimeError('Replay player failed')
  end=time.monotonic()+1
  while time.monotonic()<end:rclpy.spin_once(n,timeout_sec=.01);n.process()
  n.process(force=True)
  scores=n.scores
  summary={'quantize_stamps_to_100ns':n.quantized,'use_pose_extrapolator':use_extrapolator,'native_clouds':n.received,'compared_scans':len(scores),'missing_scan_or_tf':n.failed,'median_per_scan_mean_capped_50cm_m':float(np.median([s['mean_capped_50cm_m'] for s in scores])) if scores else None,'median_per_scan_median_m':float(np.median([s['median_m'] for s in scores])) if scores else None,'p95_per_scan_median_m':float(np.quantile([s['median_m'] for s in scores],.95)) if scores else None,'scores':scores}
  (d/'RESULT.json').write_text(json.dumps(summary,indent=2)+'\n')
  results.append({k:v for k,v in summary.items() if k!='scores'});print(json.dumps(results[-1]),flush=True)
 finally:
  for child in reversed(children):
   if child.poll() is None:
    child.send_signal(signal.SIGINT)
    try:child.wait(timeout=10)
    except subprocess.TimeoutExpired:child.kill();child.wait()
  n.destroy_node()
  for f in logs:f.close()
 time.sleep(2)
rclpy.shutdown()
after=hashlib.sha256(bag.read_bytes()).hexdigest();assert before==after
report={'method':'Raw scan transformed through published TF versus native Cartographer scan_matched_points2 at same timestamp. Replay at 2x in isolated domain86. No movement commands. This is internal timing consistency, not ground truth.','cases':results,'raw_bag_unchanged':True,'raw_sha256':before}
(root/'RESULT.json').write_text(json.dumps(report,indent=2)+'\n');print('RESULT',root,flush=True)
