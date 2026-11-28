"""Offline parameter comparisons; immutable bag, isolated ROS domain, no driving."""
import argparse,pathlib,json,subprocess,os,time,signal,hashlib
import rclpy
from cartographer_ros_msgs.srv import TrajectoryQuery

p=argparse.ArgumentParser();p.add_argument('plan',type=pathlib.Path);a=p.parse_args()
plan=json.loads(a.plan.read_text());root=pathlib.Path(plan['root']);root.mkdir(parents=True,exist_ok=True)
assert os.environ['ROS_DOMAIN_ID']=='84' and os.environ['ROS_LOCALHOST_ONLY']=='1'
bag=pathlib.Path(plan['bag']);assert bag.is_dir()
before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in bag.glob('*.db3')}
rclpy.init();client_node=rclpy.create_node('leap_offline_parameter_evaluation')
for case in plan['cases']:
    d=root/case['name'];d.mkdir(exist_ok=False)
    (d/'config.lua').write_text(case['lua']);(d/'sensors.urdf').write_text(plan['urdf'])
    (d/'CASE.json').write_text(json.dumps(case,ensure_ascii=False,indent=2)+'\n')
    started=time.monotonic();result={'name':case['name'],'input_bag':str(bag),'changes':case['changes'],'imu_used':case['imu'],'odometry_used':case['odometry']}
    try:
        cmd=['ros2','run','cartographer_ros','cartographer_offline_node','-configuration_directory',str(d),'-configuration_basenames','config.lua','-urdf_filenames',str(d/'sensors.urdf'),'-bag_filenames',str(bag),'-use_bag_transforms=false','-save_state_filename',str(d/'map.pbstream'),'-keep_running=false']
        with (d/'cartographer.log').open('x') as f:
            proc=subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,timeout=180)
        assert proc.returncode==0,'Mapping failed: inspect case log'
        with (d/'export.log').open('x') as f:
            proc=subprocess.run(['ros2','run','cartographer_ros','cartographer_pbstream_to_ros_map','-pbstream_filename',str(d/'map.pbstream'),'-map_filestem',str(d/'map'),'-resolution','0.05'],stdout=f,stderr=subprocess.STDOUT,timeout=60)
        assert proc.returncode==0
        query=['ros2','run','cartographer_ros','cartographer_offline_node','-configuration_directory',str(d),'-configuration_basenames','config.lua','-load_state_filename',str(d/'map.pbstream'),'-load_frozen_state=true','-keep_running=true']
        with (d/'query.log').open('x') as f:
            proc=subprocess.Popen(query,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
            client=None
            try:
                client=client_node.create_client(TrajectoryQuery,'trajectory_query')
                deadline=time.monotonic()+25
                while not client.wait_for_service(timeout_sec=.5):
                    assert proc.poll() is None,'Query node failed'
                    assert time.monotonic()<deadline
                request=TrajectoryQuery.Request();request.trajectory_id=0
                future=client.call_async(request);rclpy.spin_until_future_complete(client_node,future,timeout_sec=15)
                reply=future.result();assert reply is not None and reply.status.code==0
                poses=[{'t_ns':p.header.stamp.sec*10**9+p.header.stamp.nanosec,'x':p.pose.position.x,'y':p.pose.position.y,'z':p.pose.position.z,'q':[p.pose.orientation.x,p.pose.orientation.y,p.pose.orientation.z,p.pose.orientation.w]} for p in reply.trajectory]
                assert len(poses)>1
                (d/'trajectory.json').write_text(json.dumps(poses,indent=2)+'\n')
                result['trajectory_nodes']=len(poses)
            finally:
                if client:client_node.destroy_client(client)
                if proc.poll() is None:
                    os.killpg(proc.pid,signal.SIGINT)
                    try:proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:os.killpg(proc.pid,signal.SIGTERM);proc.wait(timeout=10)
        result.update(success=True,wall_seconds=time.monotonic()-started)
    except Exception as e:
        result.update(success=False,error=repr(e),wall_seconds=time.monotonic()-started)
    (d/'RESULT.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False),flush=True)
    assert result['success'],result
client_node.destroy_node();rclpy.shutdown()
after={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in bag.glob('*.db3')}
assert before==after
(root/'RAW_BAG_UNCHANGED.json').write_text(json.dumps({'before':before,'after':after,'unchanged':True},indent=2)+'\n')
