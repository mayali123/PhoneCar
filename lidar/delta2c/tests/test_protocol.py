"""All generated AD frames are synthetic tests, not user measurements."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from delta2c_protocol import Parser

PUBLIC_SPEED = bytes.fromhex('AA 00 09 11 61 AE 00 01 FA 02 CE')


def frame(version=0x13, kind=0xAD):
    payload = bytes([140])
    if kind == 0xAD:
        payload += (-2).to_bytes(2, 'big', signed=True)
        payload += (35900).to_bytes(2, 'big') + (100).to_bytes(2, 'big')
        payload += bytes([10]) + (20000).to_bytes(2, 'big')
        payload += bytes([0]) + (0).to_bytes(2, 'big')
    head = bytes([0xAA]) + (8+len(payload)).to_bytes(2, 'big')
    data = head + bytes([version, 0x61, kind]) + len(payload).to_bytes(2, 'big') + payload
    return data + (sum(data)&65535).to_bytes(2, 'big')


class ProtocolTests(unittest.TestCase):
    def test_public_speed(self):
        p = Parser()
        rows = p.feed(PUBLIC_SPEED, final=True)
        self.assertEqual(rows[0][0]['speed_hz'], 12.5)
        self.assertEqual(p.stats['speed_frame'], 1)

    def test_versions_distance_and_wrap(self):
        for v in (0x11, 0x13):
            p = Parser()
            rows = p.feed(frame(v, 0xAE)+frame(v), final=True)
            self.assertEqual(len(rows), 2)
            pts = rows[1][1]
            self.assertEqual([x['angle_deg'] for x in pts], [359.5, .5])
            self.assertEqual(pts[0]['distance_mm'], 5000)
            self.assertEqual(pts[0]['offset'], -2)
            self.assertTrue(pts[0]['candidate_valid'])
            self.assertFalse(pts[1]['candidate_valid'])

    def test_every_chunk_boundary(self):
        data = b'noise'+PUBLIC_SPEED+frame()+PUBLIC_SPEED
        for n in range(1, len(data)+1):
            p, rows = Parser(), []
            for i in range(0, len(data), n):
                rows += p.feed(data[i:i+n])
            rows += p.feed(final=True)
            self.assertEqual(len(rows), 3)
            self.assertEqual(p.stats['known_protocol_frames'], 3)

    def test_bad_checksum_noise_invalid_length_and_tail(self):
        bad = bytearray(frame())
        bad[-1] ^= 1
        p = Parser()
        rows = p.feed(b'noise\xAA\x00\x01garbage'+bad+PUBLIC_SPEED+frame()[:10], final=True)
        self.assertEqual(p.stats['speed_frame'], 1)
        self.assertEqual(p.stats['checksum_failed_complete_candidates'], 1)
        self.assertEqual(p.stats['trailing_incomplete_bytes'], 10)
        self.assertGreaterEqual(p.stats['invalid_length_candidates'], 1)

    def test_false_incomplete_header_recovery(self):
        p = Parser()
        rows = p.feed(bytes.fromhex('AA 04 00 11 61 AD 03 F8') + PUBLIC_SPEED, final=True)
        self.assertEqual(p.stats['speed_frame'], 1)
        self.assertEqual(p.stats['abandoned_incomplete_candidates'], 1)

    def test_unknown_version_preserved(self):
        p = Parser()
        rows = p.feed(frame(0x01), final=True)
        self.assertEqual(rows[0][0]['status'], 'unknown_version')
        self.assertEqual(rows[0][1], [])


if __name__ == '__main__':
    unittest.main()
