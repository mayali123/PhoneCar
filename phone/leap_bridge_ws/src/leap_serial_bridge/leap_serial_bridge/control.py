"""Velocity-only encoding for pinned LEAP firmware (native ROS/FLU axes)."""
import math
import struct

from .protocol import SCHEMA, checksum

# Ignore position, vz, acceleration and yaw; enable vx, vy and yaw_rate.
VELOCITY_MASK = 1 | 2 | 4 | 32 | 64 | 128 | 256 | 1024


def bounded_velocity(linear, angular, max_linear, max_angular):
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or
           not math.isfinite(v) for v in (linear, angular)):
        raise ValueError('Velocity must contain finite numbers')
    return (max(-max_linear, min(max_linear, linear)),
            max(-max_angular, min(max_angular, angular)))


def velocity_packet(linear, angular, sequence, boot_ms, target_system=1, target_component=1):
    """MAVLink 2 message 84. Firmware ignores coordinate_frame, uses native FLU.

    Units on the wire: m/s and rad/s. Firmware does the mm/s conversion.
    Frame 8 is BODY_NED as conventionally used with this message; do not apply
    NED/FRD sign flips: the pinned LEAP handler directly consumes vx/yaw_rate.
    """
    if not math.isfinite(linear) or not math.isfinite(angular):
        raise ValueError('Nonfinite command')
    payload = struct.pack('<I11fHBBB', boot_ms & 0xffffffff,
                          0., 0., 0., linear, 0., 0., 0., 0., 0., 0., angular,
                          VELOCITY_MASK, target_system, target_component, 8)
    header = bytes([len(payload), 0, 0, sequence % 256, 255, 190, 84, 0, 0])
    return b'\xfd' + header + payload + struct.pack(
        '<H', checksum(header + payload + bytes([SCHEMA['84']['crc']])))


class CommandWatchdog:
    def __init__(self, timeout=.5, max_linear=.15, max_angular=.6):
        self.timeout, self.max_linear, self.max_angular = timeout, max_linear, max_angular
        self.clear()

    def clear(self):
        self.velocity = (0., 0.)
        self.received = None

    def accept(self, linear, angular, now, ready):
        self.clear()
        if not ready:
            return False
        self.velocity = bounded_velocity(linear, angular, self.max_linear, self.max_angular)
        self.received = now
        return True

    def output(self, now, ready):
        if not ready or self.received is None or now - self.received >= self.timeout:
            self.clear()
        return self.velocity
