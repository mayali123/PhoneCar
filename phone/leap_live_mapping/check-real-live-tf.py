"""Stationary real telemetry check. Does not publish any robot command topic."""
import ast,json,hashlib,shutil,os,time,signal,subprocess
from pathlib import Path
root=Path.home()/'ws_carto/leap_live_mapping'
assert os.environ.get('ROS_DOMAIN_ID')=='0' and os.environ.get('ROS_LOCALHOST_ONLY')=='1'
# Reuse only the audited monitor class/helper definitions; never execute the
# recorded test module's setup, replay loop or subprocess launch code.
source=ast.parse((root/'compare-live-tf.py').read_text())
keep=[n for n in source.body if isinstance(n,(ast.Import,ast.ImportFrom)) or (isinstance(n,ast.FunctionDef) and n.name in ('pose','ns')) or (isinstance(n,ast.ClassDef) and n.name=='Monitor')]
import sys
sys.path.insert(0,str(root))
exec(compile(ast.Module(body=keep,type_ignores=[]),'<shared-tf-monitor>','exec'),globals())
from geometry_msgs.msg import TransformStamped
from std_msgs.msg import String
from rclpy.parameter import Parameter
assert hashlib.sha256((root/'sensors.urdf').read_bytes()).digest()==hashlib.sha256((root/'latest/sensors.urdf').read_bytes()).digest()
geometry=json.loads((Path.home()/'.local/state/mi6-rviz-remote/bag-geometry.json').read_text())
statics=[]
for item in geometry['static']:
 t=TransformStamped();t.header.frame_id=item['parent'];t.child_frame_id=item['child'];xyz,q=item['pose'];t.transform.translation.x,t.transform.translation.y,t.transform.translation.z=xyz;t.transform.rotation.x,t.transform.rotation.y,t.transform.rotation.z,t.transform.rotation.w=q;statics.append(t)
d=root/'validation'/time.strftime('real-tf-%Y%m%d-%H%M%S');d.mkdir(parents=True,exist_ok=False)
shutil.copy2(root/'config.lua',d/'config.lua')
rclpy.init();n=Monitor();n.set_parameters([Parameter('use_sim_time',value=False)])
assert '/finish_trajectory' not in [x[0] for x in n.get_service_names_and_types()],'Preserve existing live SLAM'
status=[];n.create_subscription(String,'/leap/control_status',lambda m:status.append(json.loads(m.data)),1)
child=None
try:
 deadline=time.monotonic()+3
 while not status and time.monotonic()<deadline:rclpy.spin_once(n,timeout_sec=.05)
 assert status and status[-1]['connected'] and status[-1]['linear']==status[-1]['angular']==0,'Stationary connected car required'
 prefix=Path(subprocess.check_output(['ros2','pkg','prefix','cartographer_ros'],text=True).strip())
 f=(d/'cartographer.log').open('w')
 child=subprocess.Popen([str(prefix/'lib/cartographer_ros/cartographer_node'),'-configuration_directory',str(d),'-configuration_basename','config.lua','--ros-args','-p','use_sim_time:=false'],stdout=f,stderr=subprocess.STDOUT)
 deadline=time.monotonic()+35
 while time.monotonic()<deadline:
  assert child.poll() is None,'Cartographer exited'
  rclpy.spin_once(n,timeout_sec=.01);n.process()
 n.process(force=True)
 scores=n.scores;assert len(scores)>=30
 v=sorted(s['median_m'] for s in scores)
 report={'mode':'fresh physical sensor data, stationary car, no commands published','native_clouds':n.received,'compared_scans':len(scores),'missing_scan_or_tf':n.failed,'median_per_scan_median_m':float(np.median(v)),'p95_per_scan_median_m':float(np.quantile(v,.95)),'max_per_scan_median_m':max(v),'header_ns_remainders':sorted({t%100 for t in n.scans}),'last_control':{k:status[-1][k] for k in ('connected','linear','angular')},'config_sha256':hashlib.sha256((d/'config.lua').read_bytes()).hexdigest()}
 (d/'RESULT.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2),flush=True);print('RESULT',d,flush=True)
 assert report['header_ns_remainders']==[0] and report['p95_per_scan_median_m']<.03
finally:
 if child is not None and child.poll() is None:
  child.send_signal(signal.SIGINT)
  try:child.wait(timeout=10)
  except subprocess.TimeoutExpired:child.kill();child.wait()
 n.destroy_node();rclpy.shutdown()
