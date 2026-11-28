"""Bounded incremental MAVLink v1/v2 framing using the pinned firmware schema."""
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import struct

SCHEMA = json.loads(Path(__file__).with_name('protocol_schema.json').read_text())['messages']


def checksum(data):
    crc = 0xffff
    for value in data:
        tmp = value ^ (crc & 0xff)
        tmp ^= (tmp << 4) & 0xff
        crc = ((crc >> 8) ^ (tmp << 8) ^ (tmp << 3) ^ (tmp >> 4)) & 0xffff
    return crc


@dataclass
class Frame:
    message_id: int
    system_id: int
    component_id: int
    sequence: int
    fields: dict


class Parser:
    def __init__(self):
        self.buffer = bytearray()
        self.stats = Counter()
        self.synchronized = False

    def _discard(self, count=1):
        del self.buffer[:count]
        self.stats['discarded_bytes' if self.synchronized else 'startup_discarded_bytes'] += count

    def feed(self, data):
        self.buffer.extend(data)
        frames = []
        while self.buffer:
            if self.buffer[0] not in (0xfd, 0xfe):
                self._discard()
                continue
            if len(self.buffer) < 3:
                break
            v2 = self.buffer[0] == 0xfd
            if v2 and self.buffer[2] & ~1:
                self._discard()
                continue
            head = 10 if v2 else 6
            if len(self.buffer) < head:
                break
            mid = int.from_bytes(self.buffer[7:10], 'little') if v2 else self.buffer[5]
            meta = SCHEMA.get(str(mid))
            length = self.buffer[1]
            if meta is None or length > meta['max_length'] or (not v2 and length != meta['min_length']):
                self.stats['invalid_header_candidates'] += 1
                self._discard()
                continue
            end = head + length
            size = end + 2 + (13 if v2 and self.buffer[2] & 1 else 0)
            if len(self.buffer) < size:
                break
            packet = bytes(self.buffer[:size])
            if checksum(packet[1:end] + bytes([meta['crc']])) != int.from_bytes(packet[end:end+2], 'little'):
                self.stats['crc_errors' if self.synchronized else 'startup_crc_candidates'] += 1
                self._discard()
                continue
            # Signed frames can be CRC-valid without an authenticated signature.
            # This receiver does not possess signing keys: do not publish them.
            if v2 and packet[2] & 1:
                self.stats['signed_frames_rejected'] += 1
                del self.buffer[:size]
                continue
            self.synchronized = True
            self.stats['valid_frames'] += 1
            payload = packet[head:end].ljust(meta['max_length'], b'\0')
            fields = {}
            for name, field in meta.get('fields', {}).items():
                count = field['count'] or 1
                values = struct.unpack_from('<' + str(count) + field['type'], payload, field['offset'])
                fields[name] = values if field['count'] else values[0]
            frames.append(Frame(mid, packet[5] if v2 else packet[3],
                                packet[6] if v2 else packet[4],
                                packet[4] if v2 else packet[2], fields))
            del self.buffer[:size]
        return frames
