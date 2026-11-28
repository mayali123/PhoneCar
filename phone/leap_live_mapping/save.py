"""Finish this new trajectory and save its state before the mapping unit is stopped."""
from pathlib import Path
import json
import sys
import rclpy
from cartographer_ros_msgs.srv import FinishTrajectory, WriteState, GetTrajectoryStates

rclpy.init()
node = rclpy.create_node('leap_live_save')
run = (Path(__file__).resolve().parent / 'latest').resolve(strict=True)


def call(kind, name, request):
    client = node.create_client(kind, name)
    try:
        if not client.wait_for_service(timeout_sec=10):
            raise RuntimeError('Service unavailable: ' + name)
        future = client.call_async(request)
        rclpy.spin_until_future_complete(node, future, timeout_sec=90)
        if not future.done() or future.result() is None:
            raise RuntimeError('Service timed out: ' + name)
        reply = future.result()
        if reply.status.code != 0:
            raise RuntimeError(str(reply.status))
        return reply
    finally:
        node.destroy_client(client)


try:
    states = call(GetTrajectoryStates, '/get_trajectory_states', GetTrajectoryStates.Request()).trajectory_states
    trajectories = dict(zip(states.trajectory_id, states.trajectory_state))
    if trajectories.get(0) == states.ACTIVE:
        request = FinishTrajectory.Request()
        request.trajectory_id = 0
        call(FinishTrajectory, '/finish_trajectory', request)
    elif trajectories.get(0) != states.FINISHED:
        raise RuntimeError('Expected live trajectory 0, got: ' + str(trajectories))
    request = WriteState.Request()
    request.filename = str(run / 'map.pbstream')
    request.include_unfinished_submaps = True
    call(WriteState, '/write_state', request)
    assert (run / 'map.pbstream').stat().st_size > 0
    (run / 'SAVED.json').write_text(json.dumps({'pbstream': request.filename,
                                             'trajectory_finished': True}, indent=2) + '\n')
    print('Saved:', request.filename)
except (RuntimeError, OSError) as error:
    print('地图未保存：' + str(error), file=sys.stderr)
    print('请先执行 ./manage.sh status 检查建图节点；本次不会停止服务或删除现有文件。', file=sys.stderr)
    sys.exit(1)
finally:
    node.destroy_node()
    rclpy.shutdown()
