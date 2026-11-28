"""Project-specific conversions, matched to the firmware's native ROS publisher."""
import math
from builtin_interfaces.msg import Time
from geometry_msgs.msg import TransformStamped
from nav_msgs.msg import Odometry
from sensor_msgs.msg import Imu, LaserScan, BatteryState, Range, JointState
from std_msgs.msg import Bool, Float32MultiArray


def stamp(ns):
    # Cartographer represents time in 100 ns ticks. Keep sensor headers and
    # derived odom TF exactly representable, avoiding waits for a future TF
    # caused by sub-tick rounding. This changes each stamp by less than 100 ns.
    ns = (int(ns) // 100) * 100
    return Time(sec=int(ns // 1000000000), nanosec=int(ns % 1000000000))


def quaternion(values):
    norm = math.sqrt(sum(x*x for x in values))
    if not math.isfinite(norm) or norm < 1e-6:
        raise ValueError('Invalid quaternion')
    return [x/norm for x in values]


def covariance(values, diagonal):
    if not values or not math.isfinite(values[0]):
        return [diagonal[i//6] if i//6 == i % 6 else 0.0 for i in range(36)]
    out = [0.0]*36
    index = 0
    for row in range(6):
        for col in range(row, 6):
            value = values[index]
            if not math.isfinite(value):
                raise ValueError('Nonfinite covariance')
            out[row*6+col] = out[col*6+row] = float(value)
            index += 1
    return out


class Converter:
    def __init__(self, frames=None):
        self.frames = frames or {'odom': 'odom', 'base': 'base_link', 'imu': 'imu_link',
                                 'laser': 'laser_frame', 'ultrasonic': 'ultrasonic_link', 'battery': 'battery'}
        self.reset()
        self.dropped_scans = 0

    def reset(self):
        self.attitude = None
        self.scan_key = None
        self.scan_parts = {}
        self.scan_stamp = None
        self.last_scan_ns = None
        self.rpm = {}

    def convert(self, frame, ns):
        mid, f = frame.message_id, frame.fields
        result = []
        if mid == 31:
            self.attitude = (f['time_boot_ms'], quaternion([f[k] for k in ('q1', 'q2', 'q3', 'q4')]))
        elif mid == 26:
            msg = Imu()
            msg.header.stamp, msg.header.frame_id = stamp(ns), self.frames['imu']
            msg.orientation.w = 1.0
            if self.attitude is not None and abs(f['time_boot_ms']-self.attitude[0]) <= 100:
                msg.orientation.w, msg.orientation.x, msg.orientation.y, msg.orientation.z = self.attitude[1]
            else:
                msg.orientation_covariance[0] = -1.0
            for axis in ('x', 'y', 'z'):
                setattr(msg.angular_velocity, axis, f[axis+'gyro']/1000.0)
                setattr(msg.linear_acceleration, axis, f[axis+'acc']*9.80665/1000.0)
            result.append(('imu', msg))
        elif mid == 331:
            # LEAP labels child_frame_id BODY_FRD but fills vx/vy/wz and q
            # straight from its native FLU ROS motion state. Preserve parity
            # with microros_publishers.cpp; applying generic FRD signs is wrong.
            if f['frame_id'] != 21 or f['child_frame_id'] != 12:
                raise ValueError('Unsupported odometry coordinate frames')
            if not all(math.isfinite(f[k]) for k in ('x', 'y', 'z', 'vx', 'vy', 'vz', 'rollspeed', 'pitchspeed', 'yawspeed')):
                raise ValueError('Nonfinite odometry')
            msg = Odometry()
            msg.header.stamp, msg.header.frame_id = stamp(ns), self.frames['odom']
            msg.child_frame_id = self.frames['base']
            msg.pose.pose.position.x, msg.pose.pose.position.y, msg.pose.pose.position.z = f['x'], f['y'], f['z']
            q = quaternion(f['q'])
            msg.pose.pose.orientation.w, msg.pose.pose.orientation.x, msg.pose.pose.orientation.y, msg.pose.pose.orientation.z = q
            msg.twist.twist.linear.x, msg.twist.twist.linear.y, msg.twist.twist.linear.z = f['vx'], f['vy'], f['vz']
            msg.twist.twist.angular.x, msg.twist.twist.angular.y, msg.twist.twist.angular.z = f['rollspeed'], f['pitchspeed'], f['yawspeed']
            msg.pose.covariance = covariance(f['pose_covariance'], [.0025, .0025, 1e6, 1e6, 1e6, .01])
            msg.twist.covariance = covariance(f['velocity_covariance'], [.01, .01, 1e6, 1e6, 1e6, .04])
            result.append(('odom', msg))
        elif mid == 330:
            if f['frame'] != 12 or f['increment'] != 1 or (f['increment_f'] not in (0., 1.)):
                raise ValueError('Unsupported lidar angular format')
            offset = f['angle_offset']
            if not math.isfinite(offset) or offset not in (0., 72., 144., 216., 288.):
                raise ValueError('Unsupported lidar slice offset')
            key = f['time_usec']
            if self.scan_key != key:
                if self.scan_parts and len(self.scan_parts) != 5:
                    self.dropped_scans += 1
                self.scan_key, self.scan_parts, self.scan_stamp = key, {}, ns
            self.scan_parts[int(offset)] = tuple(f['distances'])
            if len(self.scan_parts) == 5:
                msg = LaserScan()
                msg.header.stamp, msg.header.frame_id = stamp(self.scan_stamp), self.frames['laser']
                msg.angle_min, msg.angle_increment = 0.0, math.pi/180.0
                msg.angle_max = 359*msg.angle_increment
                # Firmware sends the completed scan in one burst; no beam
                # acquisition timestamps are supplied. Do not invent de-skew.
                msg.time_increment = 0.0
                msg.scan_time = (ns-self.last_scan_ns)/1e9 if self.last_scan_ns is not None else 0.0
                self.last_scan_ns = ns
                msg.range_min, msg.range_max = f['min_distance']/100.0, f['max_distance']/100.0
                values = []
                for start in (0, 72, 144, 216, 288):
                    for value in self.scan_parts[start]:
                        values.append(float('nan') if value in (0, 65535) else
                                      float('inf') if value > f['max_distance'] else
                                      float('-inf') if value < f['min_distance'] else value/100.0)
                msg.ranges = values
                self.scan_parts = {}
                result.append(('scan', msg))
        elif mid == 147:
            msg = BatteryState()
            msg.header.stamp, msg.header.frame_id = stamp(ns), self.frames['battery']
            valid = [v for v in f['voltages'] if v not in (0, 65535)]
            msg.voltage = sum(valid)/1000.0 if valid else float('nan')
            msg.present = bool(valid)
            msg.percentage = f['battery_remaining']/100.0 if 0 <= f['battery_remaining'] <= 100 else float('nan')
            msg.current = f['current_battery']/100.0 if f['current_battery'] != -1 else float('nan')
            msg.temperature = f['temperature']/100.0 if f['temperature'] != 32767 else float('nan')
            msg.charge = msg.capacity = msg.design_capacity = float('nan')
            msg.power_supply_status = BatteryState.POWER_SUPPLY_STATUS_DISCHARGING if valid else BatteryState.POWER_SUPPLY_STATUS_UNKNOWN
            msg.power_supply_health = BatteryState.POWER_SUPPLY_HEALTH_UNKNOWN
            msg.power_supply_technology = BatteryState.POWER_SUPPLY_TECHNOLOGY_LIPO
            result.append(('battery_state', msg))
        elif mid == 132:
            if f['type'] != 1:
                return result
            msg = Range()
            msg.header.stamp, msg.header.frame_id = stamp(ns), self.frames['ultrasonic']
            msg.radiation_type, msg.field_of_view = Range.ULTRASOUND, .26
            msg.min_range, msg.max_range = f['min_distance']/100.0, f['max_distance']/100.0
            distance = f['current_distance']/100.0
            msg.range = float('nan') if distance == 0 else float('-inf') if distance < msg.min_range else float('inf') if distance > msg.max_range else distance
            result.append(('ultrasonic', msg))
        elif mid == 339:
            if f['index'] in (0, 1) and math.isfinite(f['frequency']):
                self.rpm[f['index']] = (ns, f['frequency'])
                if len(self.rpm) == 2 and abs(self.rpm[0][0]-self.rpm[1][0]) <= 200000000:
                    rpm = [self.rpm[i][1] for i in (0, 1)]
                    result.append(('wheel_rpm', Float32MultiArray(data=rpm)))
                    joint = JointState()
                    joint.header.stamp = stamp(ns)
                    joint.name = ['left_wheel_joint', 'right_wheel_joint']
                    joint.velocity = [v*2*math.pi/60 for v in rpm]
                    result.append(('joint_states', joint))
                    self.rpm = {}
        elif mid == 254 and f['ind'] == 1:
            result.append(('motion_busy', Bool(data=f['value'] >= .5)))
        return result


def odom_transform(msg):
    transform = TransformStamped()
    transform.header, transform.child_frame_id = msg.header, msg.child_frame_id
    transform.transform.translation.x = msg.pose.pose.position.x
    transform.transform.translation.y = msg.pose.pose.position.y
    transform.transform.translation.z = msg.pose.pose.position.z
    transform.transform.rotation = msg.pose.pose.orientation
    return transform
