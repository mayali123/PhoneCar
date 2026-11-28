"""Read-only geometry summary for map/TF consistency checks."""
import sys,sqlite3,json
from pathlib import Path
from rclpy.serialization import deserialize_message
from tf2_msgs.msg import TFMessage
c=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro',uri=True)
tids={n:i for i,n in c.execute('select id,name from topics')}
def pose(t):
 v=t.transform.translation;q=t.transform.rotation
 return ((v.x,v.y,v.z),(q.x,q.y,q.z,q.w))
r={'odom':[],'online':[],'static':[]}
for topic,key in [('/tf','dynamic'),('/tf_static','static')]:
 for (data,) in c.execute('select data from messages where topic_id=? order by timestamp',(tids[topic],)):
  for t in deserialize_message(data,TFMessage).transforms:
   pair=(t.header.frame_id,t.child_frame_id)
   ns=t.header.stamp.sec*10**9+t.header.stamp.nanosec
   if pair==('odom','base_link'):r['odom'].append((ns,pose(t)))
   if pair==('map','odom'):r['online'].append((ns,pose(t)))
   if key=='static':r['static'].append({'parent':pair[0],'child':pair[1],'pose':pose(t)})
Path(sys.argv[2]).write_text(json.dumps(r))
print(json.dumps({'odom':len(r['odom']),'online':len(r['online']),'static':r['static']},indent=2))
