"""Query immutable SLAM states in an isolated ROS domain; no robot commands."""
import json,os,pathlib,subprocess,signal,time,math,sqlite3
import rclpy
from cartographer_ros_msgs.srv import TrajectoryQuery,GetTrajectoryStates
from nav_msgs.msg import Odometry
from rclpy.serialization import deserialize_message

def yaw(q):
    return math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z))
root=pathlib.Path.home()/'ws_carto/leap_mapping_runs'
out=root/'leap-20261116-225403-evaluation';out.mkdir(exist_ok=False)
cases=[('lidar_only','leap-20261116-225403-lidar-only','leap_lidar_only.lua'),
       ('lidar_imu','leap-20261116-225403-lidar-imu-upstream','leap_lidar_imu.lua')]
rclpy.init();node=rclpy.create_node('leap_readonly_trajectory_evaluation')
result={'sensor_extrinsics':'upstream stock-model defaults; not measured calibration','user_reports_same_start_end_pose':True,'cases':{}}
try:
    for label,folder,config in cases:
        run=root/folder
        argv=['ros2','run','cartographer_ros','cartographer_node',
              '-configuration_directory',str(run),'-configuration_basename',config,
              '-load_state_filename',str(run/'map.pbstream'),'-load_frozen_state=true',
              '-start_trajectory_with_default_topics=false']
        with (out/(label+'-query.log')).open('x') as log:
            proc=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            clients=[]
            try:
                states=node.create_client(GetTrajectoryStates,'get_trajectory_states');clients.append(states)
                deadline=time.monotonic()+25
                while not states.wait_for_service(timeout_sec=.5):
                    assert proc.poll() is None,'Read-only map query node exited'
                    assert time.monotonic()<deadline,'Trajectory service unavailable'
                future=states.call_async(GetTrajectoryStates.Request());rclpy.spin_until_future_complete(node,future,timeout_sec=15)
                answer=future.result();assert answer is not None and answer.status.code==0
                ids=list(answer.trajectory_states.trajectory_id);assert ids==[0],ids
                client=node.create_client(TrajectoryQuery,'trajectory_query');clients.append(client)
                assert client.wait_for_service(timeout_sec=10)
                request=TrajectoryQuery.Request();request.trajectory_id=0
                future=client.call_async(request);rclpy.spin_until_future_complete(node,future,timeout_sec=15)
                answer=future.result();assert answer is not None and answer.status.code==0
                trajectory=[{'t_ns':p.header.stamp.sec*10**9+p.header.stamp.nanosec,
                             'frame_id':p.header.frame_id,'x':p.pose.position.x,'y':p.pose.position.y,
                             'z':p.pose.position.z,'yaw':yaw(p.pose.orientation),
                             'quaternion':[p.pose.orientation.x,p.pose.orientation.y,p.pose.orientation.z,p.pose.orientation.w]} for p in answer.trajectory]
                assert len(trajectory)>1 and all(a['t_ns']<b['t_ns'] for a,b in zip(trajectory,trajectory[1:]))
                result['cases'][label]={'trajectory':trajectory,'node_count':len(trajectory),'loaded_frozen_without_starting_a_trajectory':True,'source':str(run/'map.pbstream')}
                print(label,'exported',len(trajectory),'nodes',flush=True)
            finally:
                for client in clients:node.destroy_client(client)
                if proc.poll() is None:
                    os.killpg(proc.pid,signal.SIGINT)
                    try:proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:os.killpg(proc.pid,signal.SIGTERM);proc.wait(timeout=10)
    db=pathlib.Path.home()/'rosbags/leap-20261116-225403/bag/bag_0.db3'
    c=sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True)
    rows=c.execute('SELECT messages.data FROM messages JOIN topics ON messages.topic_id=topics.id WHERE topics.name=? ORDER BY messages.id',('/odom',))
    odom=[]
    for (data,) in rows:
        msg=deserialize_message(data,Odometry)
        odom.append({'t_ns':msg.header.stamp.sec*10**9+msg.header.stamp.nanosec,
                     'x':msg.pose.pose.position.x,'y':msg.pose.pose.position.y,'yaw':yaw(msg.pose.pose.orientation)})
    result['wheel_odometry']=odom
    (out/'TRAJECTORIES.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'exported':True,'output':str(out/'TRAJECTORIES.json'),'wheel_odometry_count':len(odom),'motion_commands_sent':False}),flush=True)
finally:
    node.destroy_node();rclpy.shutdown()
