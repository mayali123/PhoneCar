"""DELTA 2C diagnostic parser; see docs/PROTOCOL.md for assumptions and verification limits.

All offsets refer to raw.bin. No distance clipping or offset compensation is applied.
"""
from collections import Counter


class Parser:
    def __init__(self):
        self.buffer = bytearray()
        self.offset = 0
        self.stats = Counter()
        self.versions = Counter()
        self.types = Counter()

    def discard(self, n):
        del self.buffer[:n]
        self.offset += n

    @staticmethod
    def header(buf):
        length = int.from_bytes(buf[1:3], 'big')
        size = int.from_bytes(buf[6:8], 'big')
        return length, size, 9 <= length <= 4096 and length == 8 + size

    def feed(self, data=b'', final=False):
        self.buffer.extend(data)
        result = []
        while self.buffer:
            start = self.buffer.find(0xAA)
            if start < 0:
                self.stats['noise_bytes'] += len(self.buffer)
                self.discard(len(self.buffer))
                break
            if start:
                self.stats['noise_bytes'] += start
                self.discard(start)
            if len(self.buffer) < 8:
                break
            length, size, reasonable = self.header(self.buffer)
            if not reasonable:
                self.stats['invalid_length_candidates'] += 1
                self.discard(1)
                continue
            if len(self.buffer) < length + 2:
                # A false AA/length must not hide a later complete valid frame.
                replacement = None
                for i in range(1, len(self.buffer) - 9):
                    if self.buffer[i] != 0xAA:
                        continue
                    candidate = self.buffer[i:]
                    n, _, ok = self.header(candidate)
                    if (ok and candidate[3] in (0x11, 0x13) and candidate[4] == 0x61
                            and len(candidate) >= n + 2
                            and sum(candidate[:n]) & 65535 == int.from_bytes(candidate[n:n+2], 'big')):
                        replacement = i
                        break
                if replacement is not None:
                    self.stats['abandoned_incomplete_candidates'] += 1
                    self.discard(replacement)
                    continue
                break
            frame = bytes(self.buffer[:length + 2])
            self.stats['complete_candidates'] += 1
            expected = sum(frame[:length]) & 65535
            received = int.from_bytes(frame[length:], 'big')
            row = {'raw_offset': self.offset, 'total_length': length + 2,
                   'length_field': length, 'data_length': size,
                   'version': f'0x{frame[3]:02X}', 'type': f'0x{frame[4]:02X}',
                   'data_type': f'0x{frame[5]:02X}', 'checksum_ok': expected == received,
                   'checksum_expected': expected, 'checksum_received': received,
                   'status': '', 'speed_raw': '', 'speed_hz': '', 'offset': '',
                   'start_raw': '', 'end_raw': '', 'point_count': 0}
            points = []
            if expected != received:
                self.stats['checksum_failed_complete_candidates'] += 1
                row['status'] = 'checksum_failed'
                result.append((row, points))
                self.discard(1)
                continue
            self.stats['checksum_valid_frames'] += 1
            self.versions[row['version']] += 1
            self.types[row['data_type']] += 1
            if frame[3] not in (0x11, 0x13):
                row['status'] = 'unknown_version'
            elif frame[4] != 0x61 or frame[5] not in (0xAE, 0xAD):
                row['status'] = 'unknown_type'
            elif frame[5] == 0xAE and size != 1:
                row['status'] = 'invalid_payload_length'
            elif frame[5] == 0xAD and (size < 10 or (size - 7) % 3):
                row['status'] = 'invalid_payload_length'
            else:
                row['status'] = 'speed_frame' if frame[5] == 0xAE else 'measurement_frame'
                self.stats['known_protocol_frames'] += 1
                row['speed_raw'], row['speed_hz'] = frame[8], frame[8] / 20
                if frame[5] == 0xAD:
                    row['offset'] = int.from_bytes(frame[9:11], 'big', signed=True)
                    row['start_raw'] = int.from_bytes(frame[11:13], 'big')
                    row['end_raw'] = int.from_bytes(frame[13:15], 'big')
                    n = (size - 7) // 3
                    row['point_count'] = n
                    s, e = row['start_raw'] / 100, row['end_raw'] / 100
                    angle_ok = 0 <= s < 360 and 0 <= e < 360
                    if e < s:
                        e += 360
                    for k in range(n):
                        q = frame[15 + k * 3]
                        distance = int.from_bytes(frame[16 + k * 3:18 + k * 3], 'big')
                        points.append({'point_index': k, 'start_raw': row['start_raw'],
                                       'end_raw': row['end_raw'], 'offset': row['offset'],
                                       'q': q, 'distance_raw': distance, 'distance_mm': distance * .25,
                                       'angle_deg': (s + (e-s)*(k+.5)/n) % 360,
                                       'angle_in_range': angle_ok,
                                       'candidate_valid': q > 0 and distance > 0,
                                       'display_keep': q > 0 and distance > 0 and angle_ok})
            self.stats[row['status']] += 1
            result.append((row, points))
            self.discard(length + 2)
        if final:
            self.stats['trailing_incomplete_bytes'] = len(self.buffer)
            self.stats['trailing_incomplete_candidates'] = int(bool(self.buffer))
        return result
