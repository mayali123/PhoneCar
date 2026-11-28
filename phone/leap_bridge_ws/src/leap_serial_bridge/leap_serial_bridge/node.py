"""ROS 2 telemetry and watchdog-protected velocity bridge for LEAP firmware."""
from collections import Counter
import json
import math
import time
import termios
import uuid

import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
from nav_msgs.msg import Odometry
from sensor_msgs.msg import Imu, LaserScan, BatteryState, Range, JointState
from std_msgs.msg import Bool, Float32MultiArray, String
from geometry_msgs.msg import Twist
from tf2_ros import TransformBroadcaster

from .protocol import Parser
from .transport import SerialInput, SerialOutput
from .control import CommandWatchdog, velocity_packet
from .conversion import Converter, odom_transform


class BootClock:
    """Align MCU boot timestamps with receipt-time ROS clock, not hardware sync."""
    def __init__(self):
        self.offset = None
        self.latest = None

    def map(self, fields, now):
        source = fields.get('time_usec')
        source = int(source)*1000 if source is not None else None
        if source is None and 'time_boot_ms' in fields:
            source = int(fields['time_boot_ms'])*1000000
        if source is None:
            return now, False
        reset = self.latest is not None and source < self.latest-5000000000
        if self.offset is None or reset:
            self.offset = now-source
        self.latest = source if reset or self.latest is None else max(source, self.latest)
        return source+self.offset, reset


class SerialBridge(Node):
    def __init__(self):
        super().__init__('leap_serial_bridge')
        defaults = {'device': '/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0',
                    'baud': 230400, 'target_system': 1, 'target_component': 1,
                    'reconnect_seconds': 2.0, 'stale_seconds': 2.0,
                    'publish_odom_tf': True, 'odom_frame': 'odom', 'base_frame': 'base_link',
                    'imu_frame': 'imu_link', 'laser_frame': 'laser_frame',
                    'ultrasonic_frame': 'ultrasonic_link', 'battery_frame': 'battery',
                    'enable_control': False, 'command_timeout': .5,
                    'control_telemetry_timeout': .5, 'max_linear': .15, 'max_angular': .6}
        for name, value in defaults.items():
            self.declare_parameter(name, value)
        self.config = {name: self.get_parameter(name).value for name in defaults}
        if self.config['reconnect_seconds'] <= 0 or self.config['stale_seconds'] <= 0:
            raise ValueError('Timeouts must be positive')
        for key in ('command_timeout', 'control_telemetry_timeout', 'max_linear', 'max_angular'):
            if not math.isfinite(self.config[key]) or self.config[key] <= 0:
                raise ValueError('Invalid positive parameter: '+key)
        self.command = CommandWatchdog(self.config['command_timeout'], self.config['max_linear'], self.config['max_angular'])
        self.tx = SerialOutput()
        self.tx_sequence = 0
        self.last_odom = self.connected_at = None
        self.instance = uuid.uuid4().hex
        self.command_sub = self.create_subscription(Twist, 'cmd_vel', self.on_command, 1)
        self.control_pub = self.create_publisher(String, 'leap/control_status', 1)
        self.converter = Converter({key: self.config[key+'_frame'] for key in
                                    ('odom', 'base', 'imu', 'laser', 'ultrasonic', 'battery')})
        self.types = {'imu': Imu, 'odom': Odometry, 'scan': LaserScan,
                      'battery_state': BatteryState, 'ultrasonic': Range,
                      'wheel_rpm': Float32MultiArray, 'joint_states': JointState, 'motion_busy': Bool}
        self.publishers_by_topic = {topic: self.create_publisher(kind, topic,
                                   qos_profile_sensor_data if topic in ('imu', 'scan', 'ultrasonic') else 10)
                                    for topic, kind in self.types.items()}
        self.diag_pub = self.create_publisher(DiagnosticArray, 'diagnostics', 10)
        self.tf = TransformBroadcaster(self) if self.config['publish_odom_tf'] else None
        self.port = None
        self.parser = Parser()
        self.clock_mapper = BootClock()
        self.totals = Counter()
        self.topic_counts = Counter()
        self.previous_counts = Counter()
        self.last_diag = time.monotonic()
        self.last_frame = None
        self.last_connect_attempt = -math.inf
        self.last_error = ''
        self.rx_bytes = self.connections = self.conversion_errors = 0
        self.create_timer(.01, self.poll)
        self.create_timer(1.0, self.diagnostics)
        self.create_timer(.05, self.send_command)
        self.create_timer(.1, self.control_status)
        self.get_logger().info('LEAP bridge (control='+str(self.config['enable_control'])+'): '+self.config['device'])

    def ready(self, now):
        return bool(self.config['enable_control'] and self.port is not None and
                    self.connected_at is not None and now-self.connected_at >= .5 and
                    self.last_odom is not None and now-self.last_odom < self.config['control_telemetry_timeout'])

    def on_command(self, msg):
        now = time.monotonic()
        try:
            # Reject unsupported axes rather than silently interpreting them.
            if any(v != 0. for v in (msg.linear.y, msg.linear.z, msg.angular.x, msg.angular.y)):
                raise ValueError('Only linear.x and angular.z are supported')
            self.command.accept(msg.linear.x, msg.angular.z, now, self.ready(now))
        except ValueError:
            self.command.clear()
            self.totals['invalid_commands'] += 1
        if self.command.velocity == (0., 0.):
            self.send_command()

    def send_command(self):
        now = time.monotonic()
        velocity = self.command.output(now, self.ready(now))
        if self.port is None or not self.config['enable_control']:
            return
        self.tx.queue(velocity_packet(*velocity, self.tx_sequence, int(now*1000),
                                     self.config['target_system'], self.config['target_component']))
        self.tx_sequence = (self.tx_sequence+1) % 256
        try:
            self.tx.pump(self.port, now)
        except OSError as error:
            self.last_error = str(error)
            self.close_port()

    def control_status(self):
        now = time.monotonic()
        velocity = self.command.output(now, self.ready(now))
        self.control_pub.publish(String(data=json.dumps({
            'connected': self.port is not None, 'ready': self.ready(now),
            'generation': self.instance+':'+str(self.connections),
            'linear': velocity[0], 'angular': velocity[1],
            'last_error': self.last_error, 'enabled': self.config['enable_control']})))

    def close_port(self):
        self.command.clear()
        self.tx = SerialOutput()
        self.last_odom = self.connected_at = None
        if self.port is not None:
            self.port.close()
            self.port = None
        self.totals.update(self.parser.stats)
        self.parser = Parser()
        self.converter.reset()
        self.clock_mapper = BootClock()
        self.last_frame = None

    def poll(self):
        now = time.monotonic()
        if self.port is None:
            if now-self.last_connect_attempt < self.config['reconnect_seconds']:
                return
            self.last_connect_attempt = now
            try:
                self.port = SerialInput(self.config['device'], self.config['baud'], self.config['enable_control'])
            except (OSError, termios.error, ValueError, AttributeError) as error:
                self.last_error = str(error)
                self.get_logger().warning('Serial unavailable: '+self.last_error)
                return
            self.connections += 1
            self.connected_at = time.monotonic()
            self.command.clear()
            self.get_logger().info('Serial connected; waiting for CRC-verified frames')
        try:
            consumed = 0
            while consumed < 65536:
                data = self.port.read()
                if not data:
                    break
                consumed += len(data)
                self.rx_bytes += len(data)
                for frame in self.parser.feed(data):
                    if (frame.system_id, frame.component_id) != (self.config['target_system'], self.config['target_component']):
                        continue
                    self.last_frame = time.monotonic()
                    ns, reset = self.clock_mapper.map(frame.fields, self.get_clock().now().nanoseconds)
                    if reset:
                        self.converter.reset()
                        self.command.clear()
                        self.last_odom = None
                        self.connected_at = time.monotonic()
                        self.get_logger().warning('MCU clock restarted: sensor caches reset')
                    try:
                        messages = self.converter.convert(frame, ns)
                    except (ValueError, OverflowError) as error:
                        self.conversion_errors += 1
                        self.last_error = str(error)
                        continue
                    for topic, message in messages:
                        self.publishers_by_topic[topic].publish(message)
                        self.topic_counts[topic] += 1
                        if topic == 'odom' and self.tf is not None:
                            self.tf.sendTransform(odom_transform(message))
                        if topic == 'odom':
                            self.last_odom = time.monotonic()
            if self.config['enable_control']:
                self.tx.pump(self.port, time.monotonic())
        except OSError as error:
            self.last_error = str(error)
            self.get_logger().warning('Serial disconnected: '+self.last_error)
            self.close_port()

    def diagnostics(self):
        now = time.monotonic()
        age = now-self.last_frame if self.last_frame is not None else math.inf
        stats = self.totals+self.parser.stats
        status = DiagnosticStatus()
        status.name = 'leap_serial_bridge/serial'
        status.hardware_id = self.config['device']
        status.level = DiagnosticStatus.OK if age < self.config['stale_seconds'] else DiagnosticStatus.ERROR
        status.message = 'receiving' if status.level == DiagnosticStatus.OK else 'no recent valid telemetry'
        values = {key: stats[key] for key in ('valid_frames', 'crc_errors', 'startup_crc_candidates',
                  'startup_discarded_bytes', 'discarded_bytes', 'invalid_header_candidates', 'signed_frames_rejected')}
        values.update(rx_bytes=self.rx_bytes, connections=self.connections,
                      conversion_errors=self.conversion_errors,
                      dropped_incomplete_scans=self.converter.dropped_scans,
                      last_frame_age_seconds=round(age, 3), last_error=self.last_error,
                      timestamp_mode='MCU boot time aligned to first receipt; not hardware synchronized')
        elapsed = now-self.last_diag
        for topic in self.types:
            values['published_'+topic] = self.topic_counts[topic]
            values['hz_'+topic] = round((self.topic_counts[topic]-self.previous_counts[topic])/elapsed, 2)
        status.values = [KeyValue(key=str(key), value=str(value)) for key, value in values.items()]
        msg = DiagnosticArray()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.status = [status]
        self.diag_pub.publish(msg)
        self.previous_counts = self.topic_counts.copy()
        self.last_diag = now

    def destroy_node(self):
        self.command.clear()
        self.send_command()
        deadline = time.monotonic()+.12
        while self.port is not None and (self.tx.pending or self.tx.latest) and time.monotonic() < deadline:
            try:
                self.tx.pump(self.port, time.monotonic())
            except OSError:
                break
            time.sleep(.005)
        self.close_port()
        return super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = SerialBridge()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
