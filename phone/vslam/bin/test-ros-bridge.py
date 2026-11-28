"""Synthetic transport/type test only. Not an ORB or physical localization test."""
import json,sys,tempfile,time,os
from pathlib import Path
assert os.environ.get('ROS_DOMAIN_ID')=='86'
sys.path.insert(0,str(Path.home()/'vslam'))
import rclpy
from rclpy.executors import SingleThreadedExecutor
from geometry_msgs.msg import PoseStamped
from nav_msgs.msg import Path as PathMsg
from sensor_msgs.msg import PointCloud2
from tf2_msgs.msg import TFMessage
from ros_pose import Bridge
rclpy.init();observer=rclpy.create_node('mi6_vslam_bridge_transport_test')
received={name:[] for name in ['pose','path','cloud','tf']}
subs=[]
for typ,topic,name in [(PoseStamped,'/vslam/camera_pose','pose'),(PathMsg,'/vslam/path','path'),(PointCloud2,'/vslam/tracked_points','cloud'),(TFMessage,'/tf','tf')]:
 subs.append(observer.create_subscription(typ,topic,lambda msg,n=name:received[n].append(msg),10))
with tempfile.TemporaryDirectory(prefix='mi6-ros-bridge-test-') as tmp:
 path=Path(tmp);(path/'points.json').write_text('[[0,0,1],[1,0,2],[0,1,2]]')
 bridge=Bridge(path/'status.json');executor=SingleThreadedExecutor();executor.add_node(bridge);executor.add_node(observer)
 start=time.monotonic();frame=0
 while time.monotonic()-start<6:
  frame+=1
  status={'mode':'live','run':tmp,'frame':frame,'state':2,'timestamp':time.monotonic(),'position':[frame*.01,0,0],'quaternion_xyzw':[0,0,0,1]}
  (path/'status.tmp').write_text(json.dumps(status));(path/'status.tmp').replace(path/'status.json')
  executor.spin_once(timeout_sec=.1)
 assert all(received.values()),{k:len(v) for k,v in received.items()}
 assert received['pose'][-1].header.frame_id=='vslam_map'
 assert received['pose'][-1].pose.orientation.w==1.0
 assert received['cloud'][-1].width==3
 assert any(t.child_frame_id=='vslam_camera_optical' for m in received['tf'] for t in m.transforms)
 report={'test':'synthetic ROS transport and numeric types; not physical SLAM','domain_id':86,'messages':{k:len(v) for k,v in received.items()},'passed':True}
 (Path.home()/'vslam/logs/ros-bridge-selftest.json').write_text(json.dumps(report,indent=2));print(json.dumps(report))
 executor.shutdown();bridge.destroy_node()
observer.destroy_node();rclpy.shutdown()
