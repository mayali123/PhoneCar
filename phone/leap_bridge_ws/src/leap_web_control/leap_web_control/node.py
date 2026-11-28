"""HTTP loop and blocking ROS executor; serial watchdog is separate."""
import asyncio
from contextlib import suppress
import json
import math
import threading
import time

from aiohttp import web
import rclpy
from rclpy.node import Node
from rclpy.executors import SingleThreadedExecutor, ExternalShutdownException
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from sensor_msgs.msg import BatteryState
from std_msgs.msg import String
from .server import Gateway


class WebControlNode(Node):
    def __init__(self):
        super().__init__('leap_web_control')
        defaults = {'bind': '0.0.0.0', 'port': 8080, 'max_linear': .15, 'max_angular': .6,
                    'web_timeout': .3, 'status_timeout': .4}
        for k, v in defaults.items():
            self.declare_parameter(k, v)
        self.config = {k: self.get_parameter(k).value for k in defaults}
        for key in ('max_linear', 'max_angular', 'web_timeout', 'status_timeout'):
            if not math.isfinite(self.config[key]) or self.config[key] <= 0:
                raise ValueError('Invalid parameter: '+key)
        self.pub = self.create_publisher(Twist, 'cmd_vel', 1)
        self.telemetry_lock = threading.Lock()
        self.status, self.status_at = {}, -math.inf
        self.odom, self.odom_at = None, -math.inf
        self.battery, self.battery_at = None, -math.inf
        self.create_subscription(String, 'leap/control_status', self.on_status, 1)
        self.create_subscription(Odometry, 'odom', self.on_odom, 1)
        self.create_subscription(BatteryState, 'battery_state', self.on_battery, 1)

    def on_status(self, msg):
        try:
            status = json.loads(msg.data)
            if not isinstance(status, dict) or type(status.get('ready')) is not bool:
                return
            with self.telemetry_lock:
                self.status, self.status_at = status, time.monotonic()
        except ValueError:
            return

    def on_odom(self, msg):
        v, w = msg.twist.twist.linear.x, msg.twist.twist.angular.z
        if math.isfinite(v) and math.isfinite(w):
            with self.telemetry_lock:
                self.odom, self.odom_at = {'linear': v, 'angular': w}, time.monotonic()

    def on_battery(self, msg):
        battery = {k: v if math.isfinite(v) else None for k, v in
                        [('voltage', msg.voltage), ('percentage', msg.percentage)]}
        with self.telemetry_lock:
            self.battery, self.battery_at = battery, time.monotonic()

    def telemetry(self):
        now = time.monotonic()
        with self.telemetry_lock:
            status, status_at = self.status, self.status_at
            odom, odom_at = self.odom, self.odom_at
            battery, battery_at = self.battery, self.battery_at
        recent = now-status_at < self.config['status_timeout']
        odom = odom if now-odom_at < .5 else None
        return {'ready': bool(recent and status.get('ready') and odom is not None),
                'connected': bool(recent and status.get('connected')),
                'generation': status.get('generation') if recent else None,
                'actual': odom,
                'battery': battery if now-battery_at < 3. else None}

    def publish(self, linear, angular):
        if rclpy.ok():
            msg = Twist()
            msg.linear.x, msg.angular.z = float(linear), float(angular)
            self.pub.publish(msg)


async def ros_loop(node, app):
    executor = SingleThreadedExecutor(context=node.context)
    executor.add_node(node)
    # Block waiting for ROS work in its own thread instead of rebuilding a wait set
    # 800 times per second in the WebSocket event loop.
    task = asyncio.get_running_loop().run_in_executor(None, executor.spin)
    try:
        yield
    finally:
        executor.shutdown(timeout_sec=2.)
        with suppress(ExternalShutdownException):
            await task
        executor.remove_node(node)


def main(args=None):
    rclpy.init(args=args)
    node = WebControlNode()
    try:
        gateway = Gateway(node.publish, node.telemetry, node.config['max_linear'],
                          node.config['max_angular'], node.config['web_timeout'])
        app = gateway.app()
        app.cleanup_ctx.append(lambda app: ros_loop(node, app))
        node.get_logger().info('LAN web control listening on port '+str(node.config['port'])+'; motion disabled until acquired')
        web.run_app(app, host=node.config['bind'], port=node.config['port'],
                    access_log=None, print=None, shutdown_timeout=2)
    finally:
        node.publish(0., 0.)
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
