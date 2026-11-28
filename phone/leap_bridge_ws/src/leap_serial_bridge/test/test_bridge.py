import math
import os
import pty
import struct
import termios

import pytest
from leap_serial_bridge.protocol import Parser, Frame, checksum, SCHEMA
from leap_serial_bridge.conversion import Converter
from leap_serial_bridge.transport import SerialInput


def packet(mid, payload, sequence=0, truncate=False):
    if truncate:
        payload = payload.rstrip(b'\0') or b'\0'
    header = bytes([len(payload), 0, 0, sequence, 1, 1])+mid.to_bytes(3, 'little')
    return b'\xfd'+header+payload+struct.pack('<H', checksum(header+payload+bytes([SCHEMA[str(mid)]['crc']])))


def test_crc_reference_vector():
    assert checksum(b'123456789') == 0x6f91


def test_chunking_payload_magic_and_recovery():
    payload = struct.pack('<I6f', 253, 0.1, 0.2, 0.3, 0., 0., 0.)
    good = packet(30, payload)
    damaged = bytearray(good)
    damaged[15] ^= 1
    parser = Parser()
    output = []
    stream = b'console log\n'+good+damaged+good
    for byte in stream:
        output.extend(parser.feed(bytes([byte])))
    assert len(output) == 2
    assert output[0].fields['time_boot_ms'] == 253
    assert output[0].fields['roll'] == pytest.approx(.1)
    assert parser.stats['crc_errors'] >= 1
    assert len(parser.buffer) < 280


def test_zero_truncation_and_false_startup_header():
    payload = struct.pack('<I6f', 1000, .1, 0., 0., 0., 0., 0.)
    parser = Parser()
    # An impossible ATTITUDE length must not consume the following real frame.
    bogus = bytes([0xfd, 255, 0, 0, 0, 1, 1, 30, 0, 0])
    frames = parser.feed(bogus+packet(30, payload, truncate=True))
    assert len(frames) == 1
    assert frames[0].fields['yawspeed'] == 0.
    assert parser.stats['crc_errors'] == 0
    assert parser.stats['invalid_header_candidates'] >= 1


def test_serial_read_only_and_settings_restored():
    master, slave = pty.openpty()
    original = termios.tcgetattr(slave)
    serial = SerialInput(os.ttyname(slave), 230400)
    try:
        assert serial.read() == b''  # No data is not a disconnect.
        os.write(master, b'hello')
        import select
        assert select.select([serial.fd], [], [], 1)[0]
        assert serial.read() == b'hello'
    finally:
        serial.close()
        assert termios.tcgetattr(slave) == original
        os.close(master)
        os.close(slave)


def f(mid, fields):
    return Frame(mid, 1, 1, 0, fields)


def test_imu_units_and_orientation_matching():
    converter = Converter()
    converter.convert(f(31, dict(time_boot_ms=100, q1=1., q2=0., q3=0., q4=0.)), 0)
    fields = dict(time_boot_ms=100, xacc=1000, yacc=0, zacc=-1000,
                  xgyro=1000, ygyro=-1000, zgyro=0)
    msg = converter.convert(f(26, fields), 1230000000)[0][1]
    assert msg.linear_acceleration.x == pytest.approx(9.80665)
    assert msg.linear_acceleration.z == pytest.approx(-9.80665)
    assert msg.angular_velocity.y == -1.
    assert msg.header.stamp.sec == 1 and msg.header.stamp.nanosec == 230000000
    assert msg.orientation.w == 1.
    fields['time_boot_ms'] = 500
    assert converter.convert(f(26, fields), 0)[0][1].orientation_covariance[0] == -1.


def scan(ts, offset, values=None):
    return f(330, dict(time_usec=ts, frame=12, increment=1, increment_f=1.,
                       angle_offset=float(offset), min_distance=2, max_distance=1200,
                       distances=values or [100]*72))


def test_scan_assembly_missing_slice_and_range_semantics():
    converter = Converter()
    for offset in (0, 72, 144, 216):
        assert converter.convert(scan(100, offset), 1) == []
    assert converter.convert(scan(200, 288), 2) == []
    assert converter.dropped_scans == 1
    # A new complete revolution cannot use any old samples.
    for offset in (0, 72, 144, 216):
        assert converter.convert(scan(300, offset), 3) == []
    values = [1201, 65535, 0, 1]+[200]*68
    msg = converter.convert(scan(300, 288, values), 3)[0][1]
    assert len(msg.ranges) == 360
    assert msg.ranges[0] == 1.
    assert msg.ranges[288] == math.inf
    assert math.isnan(msg.ranges[289]) and math.isnan(msg.ranges[290])
    assert msg.ranges[291] == -math.inf
    assert msg.ranges[359] == 2.
    assert msg.angle_max == pytest.approx(359*math.pi/180)
    assert msg.time_increment == 0.


def test_odometry_preserves_native_firmware_ros_axes():
    data = dict(frame_id=21, child_frame_id=12, x=1., y=2., z=0.,
                q=[1., 0., 0., 0.], vx=.2, vy=.1, vz=0.,
                rollspeed=0., pitchspeed=0., yawspeed=.5,
                pose_covariance=[math.nan]+[0.]*20,
                velocity_covariance=[math.nan]+[0.]*20)
    msg = Converter().convert(f(331, data), 1)[0][1]
    assert msg.pose.pose.position.y == 2.
    assert msg.twist.twist.linear.y == .1 and msg.twist.twist.angular.z == .5
    assert all(math.isfinite(v) for v in msg.pose.covariance)
    assert msg.pose.covariance[0] > 0


def test_battery_unknown_and_units():
    data = dict(voltages=[7400]+[65535]*9, battery_remaining=50,
                current_battery=-1, temperature=32767)
    msg = Converter().convert(f(147, data), 0)[0][1]
    assert msg.voltage == 7.4 and msg.percentage == .5
    assert math.isnan(msg.current) and math.isnan(msg.temperature)


def test_boot_clock_restarts():
    from leap_serial_bridge.node import BootClock
    clock = BootClock()
    assert clock.map({'time_boot_ms': 10000}, 100000000000)[0] == 100000000000
    assert clock.map({'time_boot_ms': 10020}, 100050000000)[0] == 100020000000
    assert clock.map({'time_boot_ms': 100}, 101000000000) == (101000000000, True)
