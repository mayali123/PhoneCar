#!/usr/bin/python3
"""Expose camera pose/visible points in an isolated, arbitrary-scale VSLAM frame."""
import argparse
import json
import math
import time
from pathlib import Path

import rclpy
from geometry_msgs.msg import PoseStamped, TransformStamped
from nav_msgs.msg import Path as PathMsg
from rclpy.node import Node
from sensor_msgs.msg import PointCloud2
from sensor_msgs_py import point_cloud2
from tf2_ros import TransformBroadcaster


class Bridge(Node):
    def __init__(self, status_path):
        super().__init__('mi6_orbslam3_pose')
        self.status_path = Path(status_path)
        self.tfpub = TransformBroadcaster(self)
        self.pub = self.create_publisher(PoseStamped, '/vslam/camera_pose', 10)
        self.pathpub = self.create_publisher(PathMsg, '/vslam/path', 1)
        self.cloudpub = self.create_publisher(PointCloud2, '/vslam/tracked_points', 1)
        self.path = PathMsg()
        self.path.header.frame_id = 'vslam_map'
        self.last = None
        self.lastpath = 0
        self.create_timer(.1, self.tick)

    def tick(self):
        try:
            status = json.loads(self.status_path.read_text())
            if status.get('mode') != 'live' or time.monotonic() - status['timestamp'] > 3:
                return
            key = (status['run'], status['frame'])
            if self.last and self.last[0] != key[0]:
                self.path.poses = []
                self.lastpath = 0
            if status['state'] <= 1:
                self.path.poses = []
            if key == self.last or status['state'] != 2:
                return
            xyz = list(map(float, status['position']))
            quaternion = list(map(float, status['quaternion_xyzw']))
            if len(xyz) != 3 or len(quaternion) != 4:
                return
            if not all(math.isfinite(v) for v in xyz + quaternion):
                return
        except (OSError, ValueError, KeyError, TypeError):
            return

        self.last = key
        pose = PoseStamped()
        pose.header.frame_id = 'vslam_map'
        # Reception/processing time; the current camera firmware has no exposure timestamp.
        pose.header.stamp = self.get_clock().now().to_msg()
        pose.pose.position.x, pose.pose.position.y, pose.pose.position.z = xyz
        (pose.pose.orientation.x, pose.pose.orientation.y,
         pose.pose.orientation.z, pose.pose.orientation.w) = quaternion
        self.pub.publish(pose)
        transform = TransformStamped()
        transform.header = pose.header
        transform.child_frame_id = 'vslam_camera_optical'
        transform.transform.translation.x = pose.pose.position.x
        transform.transform.translation.y = pose.pose.position.y
        transform.transform.translation.z = pose.pose.position.z
        transform.transform.rotation = pose.pose.orientation
        self.tfpub.sendTransform(transform)

        self.path.header.stamp = pose.header.stamp
        self.path.poses.append(pose)
        self.path.poses = self.path.poses[-2000:]
        if time.monotonic() - self.lastpath > 1:
            self.lastpath = time.monotonic()
            self.pathpub.publish(self.path)
            try:
                points = json.loads((Path(status['run']) / 'points.json').read_text())
                self.cloudpub.publish(point_cloud2.create_cloud_xyz32(pose.header, points))
            except (OSError, ValueError, TypeError):
                pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--status', default=str(Path.home() / 'vslam/status.json'))
    args, ros_args = parser.parse_known_args()
    rclpy.init(args=ros_args)
    node = Bridge(args.status)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
