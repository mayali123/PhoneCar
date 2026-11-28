from pathlib import Path
import json,time,math
import rclpy
from geometry_msgs.msg import PoseStamped
from nav_msgs.msg import Path as PathMsg
from sensor_msgs.msg import PointCloud2
from tf2_msgs.msg import TFMessage
rclpy.init();node=rclpy.create_node('mi6_vslam_live_check');counts=dict(pose=0,path=0,cloud=0,tf=0);last={}
def accept(kind,m):
 if kind=='tf':
  own=[t for t in m.transforms if t.child_frame_id=='vslam_camera_optical']
  if not own:return
  assert all(t.header.frame_id=='vslam_map' for t in own)
 else:
  assert m.header.frame_id=='vslam_map'
  if kind=='pose':
   v=m.pose.position;assert all(math.isfinite(x) for x in [v.x,v.y,v.z]);last['position']=[v.x,v.y,v.z]
  if kind=='path':last['path_poses']=len(m.poses)
  if kind=='cloud':last['cloud_points']=m.width*m.height
 counts[kind]+=1
subscriptions=[node.create_subscription(t,name,lambda m,k=kind:accept(k,m),10) for kind,name,t in [('pose','/vslam/camera_pose',PoseStamped),('path','/vslam/path',PathMsg),('cloud','/vslam/tracked_points',PointCloud2),('tf','/tf',TFMessage)]]
end=time.monotonic()+8
while time.monotonic()<end:rclpy.spin_once(node,timeout_sec=.2)
passed=all(v>0 for v in counts.values()) and last.get('cloud_points',0)>0 and last.get('path_poses',0)>1
report={'test':'actual live camera ROS topics; read-only subscriptions, no vehicle commands','counts':counts,'last':last,'passed':passed,'units':'arbitrary monocular units, not metres'}
(Path.home()/'vslam/logs/live-ros-check.json').write_text(json.dumps(report,indent=2));print(json.dumps(report));node.destroy_node();rclpy.shutdown();assert passed
