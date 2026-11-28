import math
import struct
import pytest
from leap_serial_bridge.control import CommandWatchdog, VELOCITY_MASK, velocity_packet
from leap_serial_bridge.protocol import checksum
from leap_serial_bridge.transport import SerialOutput


def test_velocity_wire_layout_and_reference_crc():
    frame = velocity_packet(.15, -.6, 255, 123, 1, 1)
    assert frame[:10] == bytes([253, 53, 0, 0, 255, 255, 190, 84, 0, 0])
    fields = struct.unpack('<I11fHBBB', frame[10:-2])
    assert fields[0] == 123
    assert fields[4] == pytest.approx(.15)
    assert fields[11] == pytest.approx(-.6)
    assert fields[1:4] == (0., 0., 0.) and fields[5:11] == (0.,)*6
    assert fields[12:] == (1511, 1, 1, 8)
    assert checksum(frame[1:-2]+bytes([143])) == int.from_bytes(frame[-2:], 'little')
    assert struct.unpack('<I11fHBBB', velocity_packet(0., 0., 0, 0)[10:-2])[1:12] == (0.,)*11


def test_watchdog_limits_expiry_and_reconnect():
    watch = CommandWatchdog()
    assert not watch.accept(.1, .2, 0, False)
    assert watch.output(.1, True) == (0., 0.)
    assert watch.accept(10., -10., 1, True)
    assert watch.output(1.49, True) == (.15, -.6)
    assert watch.output(1.5, True) == (0., 0.)
    watch.accept(.1, .2, 2, True)
    assert watch.output(2.1, False) == (0., 0.)
    assert watch.output(2.2, True) == (0., 0.)
    for val in (math.nan, math.inf, True, '0.1'):
        with pytest.raises(ValueError): watch.accept(val, 0., 3, True)
        assert watch.output(3, True) == (0., 0.)


def test_partial_write_stop_replaces_queued_movement():
    class Port:
        data = b''
        def write(self, data):
            n = min(3, len(data)); self.data += data[:n]; return n
    port = Port(); tx = SerialOutput()
    tx.queue(b'FIRSTFRAME'); tx.pump(port, 0)
    tx.queue(b'OLDQUEUED'); tx.queue(b'STOP')
    for i in range(5): tx.pump(port, .01*i)
    assert port.data == b'FIRSTFRAMESTOP'
    assert not tx.pending and not tx.latest


def test_stalled_output_expires_without_replaying():
    class Blocked:
        def write(self, data): return 0
    tx = SerialOutput(); tx.queue(b'FRAME'); tx.pump(Blocked(), 0)
    with pytest.raises(OSError): tx.pump(Blocked(), .1)
