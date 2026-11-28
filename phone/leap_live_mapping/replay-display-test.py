#!/usr/bin/env python3
"""Read-only final-map replay in domain 85, with matching optimized trajectory.

Raw scans and sensor timestamps are unchanged. Only the replay map->odom edge
is regenerated from the SAME pbstream that generated the displayed map.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import time
import yaml
import numpy as np
from PIL import Image
import rclpy
from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy
from rclpy.serialization import deserialize_message
from geometry_msgs.msg import TransformStamped
from nav_msgs.msg import OccupancyGrid
from tf2_msgs.msg import TFMessage
from pbstream_trajectory import read_trajectory
from replay_alignment import corrections


def transform_pose(t):
    v,q = t.transform.translation,t.transform.rotation
    return ((v.x,v.y,v.z),(q.x,q.y,q.z,q.w))


def load_geometry(bag):
    connection = sqlite3.connect('file:' + str(bag) + '?mode=ro', uri=True)
    try:
        topics = {n:i for i,n in connection.execute('select id,name from topics')}
        odometry, static = {}, {}
        for name in ('/tf', '/tf_static'):
            for (data,) in connection.execute(
                    'select data from messages where topic_id=? order by timestamp', (topics[name],)):
                for t in deserialize_message(data, TFMessage).transforms:
                    pair = (t.header.frame_id, t.child_frame_id)
                    if pair == ('odom', 'base_link') and name == '/tf':
                        ns = t.header.stamp.sec*10**9 + t.header.stamp.nanosec
                        pose = transform_pose(t)
                        if ns in odometry and odometry[ns] != pose:
                            raise ValueError('Conflicting odometry transforms')
                        odometry[ns] = pose
                    if name == '/tf_static':
                        if pair in static and transform_pose(static[pair]) != transform_pose(t):
                            raise ValueError('Changing static sensor extrinsics')
                        static[pair] = t
        mount = transform_pose(static[('base_link','imu_link')])
        return sorted(odometry.items()), list(static.values()), mount
    finally:
        connection.close()


def load_map(run):
    cfg = yaml.safe_load((run/'map.yaml').read_text())
    image = Path(cfg['image'])
    # Exported YAML can contain the original absolute phone path. The paired
    # map.pgm in this run is authoritative when moving the complete run.
    image = run/image.name
    pixels = np.array(Image.open(image).convert('L'))
    prob = pixels/255.0 if cfg.get('negate',0) else (255.0-pixels)/255.0
    cells = np.full(pixels.shape,-1,dtype=np.int8)
    cells[prob < cfg['free_thresh']] = 0
    cells[prob > cfg['occupied_thresh']] = 100
    m = OccupancyGrid()
    m.header.frame_id = 'map'
    m.info.resolution = cfg['resolution']
    m.info.height,m.info.width = pixels.shape
    m.info.origin.position.x,m.info.origin.position.y = cfg['origin'][:2]
    m.info.origin.orientation.z = math.sin(cfg['origin'][2]/2)
    m.info.origin.orientation.w = math.cos(cfg['origin'][2]/2)
    m.data = np.flipud(cells).flatten().tolist()
    return m


def main():
    if os.environ.get('ROS_DOMAIN_ID') != '85' or os.environ.get('ROS_LOCALHOST_ONLY') != '1':
        raise SystemExit('Replay test requires isolated ROS_DOMAIN_ID=85 and ROS_LOCALHOST_ONLY=1')
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',type=Path,default=Path.home()/'ws_carto/leap_live_mapping/latest')
    args = p.parse_args()
    run = args.run.resolve()
    # This implementation follows the recorded rig and the paired tracking frame.
    import re
    lua = (run/'config.lua').read_text()
    for pattern in (r'tracking_frame\s*=\s*"imu_link"', r'published_frame\s*=\s*"odom"',
                    r'publish_frame_projected_to_2d\s*=\s*true'):
        if not re.search(pattern,lua):
            raise ValueError('Unsupported paired frame configuration')
    trajectory = read_trajectory(run/'map.pbstream')
    odometry,static,mount = load_geometry(run/'bag/bag_0.db3')
    correction = corrections(trajectory,odometry,mount)
    state = Path.home()/'.local/state/mi6-rviz-remote'
    state.mkdir(parents=True,exist_ok=True)
    report = {'mode':'final map + final optimized map->odom corrections', 'run':str(run),
              'pbstream_sha256':hashlib.sha256((run/'map.pbstream').read_bytes()).hexdigest(),
              'optimized_nodes':len(trajectory),'supported_correction_nodes':len(correction.times),
              'support_start_ns':correction.times[0],'support_end_ns':correction.times[-1],
              'sensor_stamps_and_ranges_unchanged':True,
              'boundary_policy':'hold nearest map->odom correction outside optimized node support; retain recorded odometry',
              'motion_deskew':False,'domain':85}
    (state/'replay-alignment.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report),flush=True)
    rclpy.init()
    n = rclpy.create_node('rviz_final_map_replay')
    qos = QoSProfile(depth=1,durability=DurabilityPolicy.TRANSIENT_LOCAL,
                     reliability=ReliabilityPolicy.RELIABLE)
    map_pub = n.create_publisher(OccupancyGrid,'/map',qos)
    static_pub = n.create_publisher(TFMessage,'/tf_static',qos)
    tf_pub = n.create_publisher(TFMessage,'/tf',100)
    m = load_map(run)
    static_message = TFMessage(transforms=static)
    map_pub.publish(m)
    static_pub.publish(static_message)
    n.create_timer(1.,lambda:map_pub.publish(m))
    # Repeating the identical static transforms is safe and handles loop resets.
    n.create_timer(2.,lambda:static_pub.publish(static_message))
    counters = {'discarded_historical_map_tf':0,'corrected_tf':0,'boundary_clamps':0}
    def recorded_tf(message):
        output = []
        for t in message.transforms:
            if (t.header.frame_id,t.child_frame_id) == ('map','odom'):
                counters['discarded_historical_map_tf'] += 1
                continue
            output.append(t)
            if (t.header.frame_id,t.child_frame_id) == ('odom','base_link'):
                ns = t.header.stamp.sec*10**9+t.header.stamp.nanosec
                if not correction.times[0] <= ns <= correction.times[-1]:
                    counters['boundary_clamps'] += 1
                xyz,q = correction.at(ns,clamp=True)
                c = TransformStamped()
                c.header.stamp = t.header.stamp
                c.header.frame_id,c.child_frame_id = 'map','odom'
                c.transform.translation.x,c.transform.translation.y,c.transform.translation.z = xyz
                c.transform.rotation.x,c.transform.rotation.y,c.transform.rotation.z,c.transform.rotation.w = q
                output.append(c)
                counters['corrected_tf'] += 1
        if output:
            tf_pub.publish(TFMessage(transforms=output))
    n.create_subscription(TFMessage,'/replay/recorded_tf',recorded_tf,100)
    def status():
        (state/'replay-counters.json').write_text(json.dumps(counters,indent=2)+'\n')
    n.create_timer(5.,status)
    bag = None
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,stop)
    try:
        # Reserve the historical TF topic for this isolated replay. Raw /scan
        # messages are replayed unchanged; no command topic is selected.
        bag = subprocess.Popen(['ros2','bag','play',str(run/'bag'),'--clock','40',
                                '--loop','--disable-keyboard-controls',
                                '--topics','/scan','/tf',
                                '--remap','/tf:=/replay/recorded_tf'])
        while bag.poll() is None:
            rclpy.spin_once(n,timeout_sec=.1)
        if bag.returncode:
            raise RuntimeError('Bag replay failed')
    except KeyboardInterrupt:
        pass
    finally:
        status()
        if bag is not None and bag.poll() is None:
            bag.send_signal(signal.SIGINT)
            try:
                bag.wait(timeout=5)
            except subprocess.TimeoutExpired:
                bag.terminate()
                bag.wait(timeout=5)
        n.destroy_node()
        rclpy.shutdown()

if __name__ == '__main__':
    main()
