#!/usr/bin/env python3
"""Protect only SLAM's odometry input; leave raw telemetry, control and TF intact."""
from collections import Counter


class StampGuard:
    def __init__(self):
        self.last_tick = None
        self.counts = Counter()

    def accept(self, sec, nanosec):
        # Bridge stamps are already aligned to Cartographer's 100 ns ticks.
        if sec < 0 or not 0 <= nanosec < 1000000000:
            self.counts['invalid'] += 1
            return False
        tick = sec * 10000000 + nanosec // 100
        if self.last_tick is not None and tick <= self.last_tick:
            self.counts['duplicate' if tick == self.last_tick else 'backwards'] += 1
            return False
        self.last_tick = tick
        self.counts['accepted'] += 1
        return True


def main():
    import rclpy
    from nav_msgs.msg import Odometry
    from rclpy.node import Node

    class OdomGuard(Node):
        def __init__(self):
            super().__init__('leap_mapping_odom_guard')
            self.guard = StampGuard()
            self.publisher = self.create_publisher(Odometry, '/leap_mapping/odom', 10)
            self.subscription = self.create_subscription(Odometry, '/odom', self.sample, 10)
            self.create_timer(30, self.report)

        def sample(self, msg):
            stamp = msg.header.stamp
            if self.guard.accept(stamp.sec, stamp.nanosec):
                self.publisher.publish(msg)
            else:
                dropped = sum(self.guard.counts[k] for k in ('duplicate', 'backwards', 'invalid'))
                if dropped == 1 or dropped % 100 == 0:
                    self.get_logger().warning('Rejected non-increasing SLAM odometry stamp; ' + str(dict(self.guard.counts)))

        def report(self):
            self.get_logger().info('SLAM odometry stamps: ' + str(dict(self.guard.counts)))

    rclpy.init()
    node = OdomGuard()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
