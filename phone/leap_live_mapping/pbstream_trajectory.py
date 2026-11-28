#!/usr/bin/env python3
"""Read final tracking poses from Cartographer format-v2 pbstream, without ROS.

Field layout and stream format:
https://github.com/cartographer-project/cartographer/tree/master/cartographer/mapping/proto
https://github.com/cartographer-project/cartographer/blob/master/cartographer/io/proto_stream.cc
This is a bounded read-only parser, not a serializer or a SLAM estimator.
"""
import argparse
import gzip
import io
import json
import math
from pathlib import Path
import struct

MAX_RECORD = 64 * 1024 * 1024
EPOCH_TICKS = 621355968000000000

def varint(data, pos):
    value = 0
    for shift in range(0, 70, 7):
        if pos >= len(data):
            raise ValueError('Truncated protobuf varint')
        byte = data[pos]
        pos += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, pos
    raise ValueError('Oversized protobuf varint')

def fields(data):
    """Keep field multiplicity; protobuf absent scalar fields default to zero."""
    result = {}
    pos = 0
    while pos < len(data):
        tag, pos = varint(data, pos)
        number, wire = tag >> 3, tag & 7
        if number == 0:
            raise ValueError('Invalid protobuf field zero')
        if wire == 0:
            value, pos = varint(data, pos)
        else:
            if wire == 1:
                count = 8
            elif wire == 5:
                count = 4
            elif wire == 2:
                count, pos = varint(data, pos)
            else:
                raise ValueError('Unsupported protobuf wire type')
            if pos + count > len(data):
                raise ValueError('Truncated protobuf field')
            value = data[pos:pos + count]
            pos += count
        result.setdefault(number, []).append((wire, value))
    return result

def one(message, number, wire, default=None):
    if number not in message:
        return default
    values = message[number]
    if len(values) != 1 or values[0][0] != wire:
        raise ValueError('Unexpected protobuf field type/multiplicity')
    return values[0][1]

def doubles(data, count):
    f = fields(data)
    return [struct.unpack('<d', one(f, i, 1, bytes(8)))[0]
            for i in range(1, count + 1)]

def record(stream):
    raw = stream.read(8)
    if len(raw) != 8:
        raise ValueError('Missing pbstream record')
    size = struct.unpack('<Q', raw)[0]
    if not 0 < size <= MAX_RECORD:
        raise ValueError('Invalid pbstream record size')
    data = stream.read(size)
    if len(data) != size:
        raise ValueError('Truncated pbstream record')
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as source:
        expanded = source.read(MAX_RECORD + 1)
    if len(expanded) > MAX_RECORD:
        raise ValueError('Oversized decompressed protobuf')
    return fields(expanded)

def read_trajectory(path, trajectory_id=0):
    with Path(path).open('rb') as stream:
        if stream.read(8) != struct.pack('<Q', 0x7b1d1f7b5bf501db):
            raise ValueError('Not a Cartographer pbstream')
        if one(record(stream), 1, 0) != 2:
            raise ValueError('Only Cartographer pbstream version 2 is supported')
        graph = fields(one(record(stream), 1, 2, b''))
    matches = []
    for wire, data in graph.get(4, []):
        if wire != 2:
            raise ValueError('Invalid trajectory message')
        trajectory = fields(data)
        if one(trajectory, 3, 0, 0) != trajectory_id:
            continue
        for node_wire, node_data in trajectory.get(1, []):
            if node_wire != 2:
                raise ValueError('Invalid node message')
            node = fields(node_data)
            pose = fields(one(node, 5, 2, b''))
            xyz = doubles(one(pose, 1, 2, b''), 3)
            quat = doubles(one(pose, 2, 2, b''), 4)
            length = math.sqrt(sum(v*v for v in quat))
            if not all(math.isfinite(v) for v in xyz + quat) or abs(length - 1) > 1e-5:
                raise ValueError('Invalid optimized pose')
            ticks = one(node, 1, 0)
            if ticks is None or ticks < EPOCH_TICKS:
                raise ValueError('Unsupported trajectory timestamp')
            matches.append({'t_ns': (ticks - EPOCH_TICKS) * 100,
                            'x': xyz[0], 'y': xyz[1], 'z': xyz[2],
                            'q': [v/length for v in quat]})
    if len(matches) < 2 or any(a['t_ns'] >= b['t_ns'] for a, b in zip(matches, matches[1:])):
        raise ValueError('Missing or unordered optimized trajectory')
    return matches

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('pbstream', type=Path)
    p.add_argument('--trajectory-id', type=int, default=0)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    result = read_trajectory(args.pbstream, args.trajectory_id)
    # Refuse to replace an existing result; input is always read-only.
    with args.output.open('x') as f:
        json.dump(result, f, indent=2)
        f.write('\n')
    print(f'{len(result)} optimized tracking poses -> {args.output}')
