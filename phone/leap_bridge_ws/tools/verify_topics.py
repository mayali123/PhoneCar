#!/usr/bin/env python3
"""Observe published ROS messages without opening the serial port."""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from diagnostic_msgs.msg import DiagnosticArray
from nav_msgs.msg import Odometry
from sensor_msgs.msg import Imu, LaserScan, BatteryState, Range, JointState
from std_msgs.msg import Bool, Float32MultiArray


class Probe(Node):
    def __init__(self, namespace=''):
        super().__init__('leap_bridge_probe_'+str(os.getpid()))
        self.counts = Counter()
        self.invalid = Counter()
        self.first, self.last, self.samples = {}, {}, {}
        self.subscriptions_kept = []
        types = {'imu': Imu, 'odom': Odometry, 'scan': LaserScan,
                 'battery_state': BatteryState, 'ultrasonic': Range,
                 'wheel_rpm': Float32MultiArray, 'joint_states': JointState,
                 'motion_busy': Bool, 'diagnostics': DiagnosticArray}
        for topic, kind in types.items():
            self.subscriptions_kept.append(self.create_subscription(
                kind, '/'+namespace.strip('/')+'/'+topic if namespace else '/'+topic,
                lambda msg, name=topic: self.observe(name, msg), qos_profile_sensor_data))

    def observe(self, topic, msg):
        now = time.monotonic()
        self.counts[topic] += 1
        self.first.setdefault(topic, now)
        self.last[topic] = now
        sample = {}
        if hasattr(msg, 'header'):
            sample['frame_id'] = msg.header.frame_id
            sample['stamp'] = [msg.header.stamp.sec, msg.header.stamp.nanosec]
        if topic == 'imu':
            sample.update(acceleration=[getattr(msg.linear_acceleration, a) for a in 'xyz'],
                          angular_velocity=[getattr(msg.angular_velocity, a) for a in 'xyz'],
                          quaternion=[getattr(msg.orientation, a) for a in 'wxyz'])
            if not all(math.isfinite(v) for v in sample['acceleration']+sample['angular_velocity']):
                self.invalid[topic] += 1
        elif topic == 'odom':
            sample.update(child_frame_id=msg.child_frame_id,
                          position=[getattr(msg.pose.pose.position, a) for a in 'xyz'],
                          linear_velocity=[getattr(msg.twist.twist.linear, a) for a in 'xyz'],
                          angular_velocity=[getattr(msg.twist.twist.angular, a) for a in 'xyz'])
            if not all(math.isfinite(v) for v in sample['position']+sample['linear_velocity']+sample['angular_velocity']):
                self.invalid[topic] += 1
        elif topic == 'scan':
            sample.update(points=len(msg.ranges), finite_points=sum(math.isfinite(v) for v in msg.ranges),
                          angle_increment=msg.angle_increment, range_min=msg.range_min,
                          range_max=msg.range_max, scan_time=msg.scan_time)
            if len(msg.ranges) != 360 or abs(msg.angle_increment-math.pi/180) > 1e-6:
                self.invalid[topic] += 1
        elif topic == 'battery_state':
            sample.update(voltage=msg.voltage if math.isfinite(msg.voltage) else None,
                          percentage=msg.percentage if math.isfinite(msg.percentage) else None)
        elif topic == 'ultrasonic':
            sample['range_m'] = msg.range if math.isfinite(msg.range) else str(msg.range)
        elif topic == 'wheel_rpm':
            sample['rpm'] = list(msg.data)
        elif topic == 'joint_states':
            sample.update(names=list(msg.name), velocity=list(msg.velocity))
        elif topic == 'motion_busy':
            sample['busy'] = msg.data
        elif topic == 'diagnostics':
            level = msg.status[0].level
            sample = {'level': int.from_bytes(level, 'little') if isinstance(level, bytes) else int(level),
                      'values': {v.key: v.value for v in msg.status[0].values}}
        self.samples[topic] = sample

    def report(self):
        expected = {'imu', 'odom', 'scan', 'battery_state', 'ultrasonic',
                    'wheel_rpm', 'joint_states', 'motion_busy', 'diagnostics'}
        missing = sorted(expected-set(self.counts))
        return {'ros_distro': os.environ.get('ROS_DISTRO'), 'counts': dict(self.counts),
                'rates_hz': {k: round((self.counts[k]-1)/max(self.last[k]-self.first[k], 1e-9), 2)
                             for k in self.counts}, 'invalid_messages': dict(self.invalid),
                'latest': self.samples, 'missing_topics': missing,
                'passed': not missing and not self.invalid and
                          self.samples.get('diagnostics', {}).get('level') == 0}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--seconds', type=float, default=15.)
    parser.add_argument('--namespace', default='')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    rclpy.init()
    probe = Probe(args.namespace)
    try:
        deadline = time.monotonic()+args.seconds
        while time.monotonic() < deadline:
            rclpy.spin_once(probe, timeout_sec=.1)
        report = probe.report()
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps(report, indent=2))
        return 0 if report['passed'] else 1
    finally:
        probe.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    raise SystemExit(main())
