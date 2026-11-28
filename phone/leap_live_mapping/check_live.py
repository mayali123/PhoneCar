"""Read-only check of live sensors, occupancy maps and the map-to-base TF chain."""
import json
import math
import time
import rclpy
from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy, qos_profile_sensor_data
from rclpy.time import Time
from nav_msgs.msg import OccupancyGrid, Odometry
from sensor_msgs.msg import LaserScan, Imu
from tf2_ros import Buffer, TransformListener

rclpy.init()
node = rclpy.create_node('leap_live_mapping_check')
counts = {}
map_info = {}
buffer = Buffer()
listener = TransformListener(buffer, node)


def count(topic, message):
    counts[topic] = counts.get(topic, 0) + 1
    if topic == '/map':
        map_info.update(width=message.info.width, height=message.info.height,
                        resolution=message.info.resolution, frame=message.header.frame_id,
                        known_cells=sum(v >= 0 for v in message.data),
                        occupied_cells=sum(v > 50 for v in message.data))


subscriptions = [node.create_subscription(
    kind, topic, lambda m, topic=topic: count(topic, m), qos_profile_sensor_data)
    for topic, kind in [('/scan', LaserScan), ('/imu', Imu), ('/odom', Odometry)]]
subscriptions.append(node.create_subscription(
    OccupancyGrid, '/map', lambda m: count('/map', m),
    QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
               reliability=ReliabilityPolicy.RELIABLE)))
started = time.monotonic()
while time.monotonic() - started < 12:
    rclpy.spin_once(node, timeout_sec=0.1)
result = {'duration_s': time.monotonic() - started, 'messages': counts, 'map': map_info}
try:
    tf = buffer.lookup_transform('map', 'base_link', Time())
    position = tf.transform.translation
    result['map_to_base'] = [position.x, position.y, position.z]
    result['tf_ok'] = all(math.isfinite(v) for v in result['map_to_base'])
except Exception as e:
    result.update(tf_ok=False, tf_error=str(e))
result['ok'] = (all(counts.get(t, 0) > 1 for t in ['/scan', '/imu', '/odom', '/map'])
                and map_info.get('occupied_cells', 0) > 0 and result['tf_ok'])
print(json.dumps(result, indent=2))
node.destroy_node()
rclpy.shutdown()
raise SystemExit(0 if result['ok'] else 1)
