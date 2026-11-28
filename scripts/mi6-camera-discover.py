#!/usr/bin/env python3
"""Passively find LEAP ESP32-S3 cameras on the current LAN; no motion/config writes."""
import argparse
import json
import socket
import struct
import time


def crc(data, extra):
    result = 0xffff
    for value in bytes(data) + bytes([extra]):
        tmp = value ^ (result & 0xff)
        tmp = (tmp ^ (tmp << 4)) & 0xff
        result = ((result >> 8) ^ (tmp << 8) ^ (tmp << 3) ^ (tmp >> 4)) & 0xffff
    return result


def messages(packet):
    pos = 0
    while pos + 12 <= len(packet):
        if packet[pos] != 0xfd:
            pos += 1
            continue
        size = packet[pos+1]
        end = pos + 12 + size
        if end > len(packet):
            return
        frame = packet[pos:end]
        kind = int.from_bytes(frame[7:10], 'little')
        extra = {0: 50, 253: 83}.get(kind)
        if extra is not None and crc(frame[1:-2], extra) == struct.unpack('<H', frame[-2:])[0]:
            yield kind, frame[10:-2]
        pos = end + (13 if frame[2] & 1 else 0)


def discover(seconds, port):
    devices = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(('0.0.0.0', port))
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            sock.settimeout(max(.01, deadline-time.monotonic()))
            try:
                packet, address = sock.recvfrom(4096)
            except socket.timeout:
                break
            for kind, payload in messages(packet):
                is_camera = kind == 0 and len(payload) >= 5 and payload[4] == 30
                text = payload[1:51].split(b'\0', 1)[0].decode('utf-8', errors='replace') if kind == 253 else ''
                known = text.startswith(('DEVICE_NAME:Maturo_CAM_', 'DEVICE_TYPE:maturo_esp32s3_cam'))
                if is_camera or known:
                    devices.setdefault(address[0], {'ip': address[0], 'stream_url': 'http://'+address[0]+':81/'})
                if address[0] in devices and text.startswith(('DEVICE_NAME:', 'DEVICE_TYPE:')):
                    key, value = text.split(':', 1)
                    devices[address[0]][key.lower()] = value
    return list(devices.values())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seconds', type=float, default=6)
    p.add_argument('--port', type=int, default=33333)
    a = p.parse_args()
    if not 1 <= a.seconds <= 60 or not 1 <= a.port <= 65535:
        p.error('seconds: 1..60; port: 1..65535')
    result = discover(a.seconds, a.port)
    print(json.dumps({'cameras': result, 'passive_only': True}, ensure_ascii=False, indent=2))
    if not result:
        print('No camera broadcast received. Check power, 2.4 GHz provisioning, or hotspot connected-device list.')
    return 0 if result else 2


if __name__ == '__main__':
    raise SystemExit(main())
