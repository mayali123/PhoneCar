#!/usr/bin/env python3
"""Offline analysis; never opens a serial port."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from delta2c_protocol import Parser


def csv_write(path, rows, fields):
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('raw', type=Path)
    ap.add_argument('--out', type=Path)
    args = ap.parse_args()
    out = args.out or args.raw.parent
    out.mkdir(parents=True, exist_ok=True)
    parser, frames, points = Parser(), [], []
    digest, total = hashlib.sha256(), 0
    def consume(rows):
        for row, samples in rows:
            row['frame_index'] = len(frames)
            for pt in samples:
                pt['frame_index'] = row['frame_index']
            frames.append(row)
            points.extend(samples)
    with args.raw.open('rb') as f:
        while True:
            block = f.read(65536)
            if not block:
                break
            total += len(block)
            digest.update(block)
            consume(parser.feed(block))
    consume(parser.feed(final=True))
    frame_fields = ['frame_index', 'raw_offset', 'total_length', 'length_field', 'data_length',
                    'version', 'type', 'data_type', 'checksum_ok', 'checksum_expected',
                    'checksum_received', 'status', 'speed_raw', 'speed_hz', 'offset',
                    'start_raw', 'end_raw', 'point_count']
    point_fields = ['frame_index', 'point_index', 'start_raw', 'end_raw', 'offset', 'q',
                    'distance_raw', 'distance_mm', 'angle_deg', 'angle_in_range',
                    'candidate_valid', 'display_keep']
    csv_write(out/'frames.csv', frames, frame_fields)
    csv_write(out/'points.csv', points, point_fields)
    valid = [pt for pt in points if pt['candidate_valid']]
    display = [pt for pt in valid if pt['display_keep']]
    speeds = [row['speed_hz'] for row in frames if row['speed_hz'] != '']
    metadata = {}
    if (args.raw.parent/'metadata.json').exists():
        metadata = json.loads((args.raw.parent/'metadata.json').read_text())
    duration = metadata.get('duration_seconds')
    synthetic = metadata.get('data_source') == 'synthetic_demo'
    bins = {int(pt['angle_deg']) for pt in display}
    summary = {'raw_bytes': total, 'raw_sha256': digest.hexdigest(),
               'counts': dict(parser.stats), 'versions': dict(parser.versions),
               'checksum_valid_data_types': dict(parser.types),
               'points_total': len(points), 'candidate_valid_points': len(valid),
               'candidate_valid_ratio': len(valid)/len(points) if points else None,
               'candidate_distance_mm_min': min((pt['distance_mm'] for pt in valid), default=None),
               'candidate_distance_mm_max': max((pt['distance_mm'] for pt in valid), default=None),
               'speed_hz_min': min(speeds, default=None), 'speed_hz_max': max(speeds, default=None),
               'occupied_one_degree_bins': len(bins),
               'points_per_host_second': len(points)/duration if duration else None,
               'duration_seconds': duration, 'synthetic_data': synthetic,
               'data_source': metadata.get('data_source', 'unspecified'),
               'checksum_statistics_denominator': 'complete_candidates (overlapping candidates possible during resync)',
               'physical_distance_verification': 'unknown',
               'protocol_source': 'docs/PROTOCOL.md; independent implementation, see docs/SOURCES.md',
               'angle_and_distance_interpretation': 'provisional; no offset correction; 0.25 mm/raw unit'}
    if synthetic:
        level, conclusion = None, '合成示例数据解析完成；不构成任何实物雷达链路或精度验收。'
    elif valid:
        level, conclusion = 5, '存在合法测距帧和候选有效点；物理距离比例及目标移动响应尚未核验。'
    elif parser.stats['speed_frame'] or parser.stats['measurement_frame']:
        level, conclusion = 4, '已识别雷达协议与转速字段；有效测距尚未验证。'
    elif parser.stats['known_protocol_frames']:
        level, conclusion = 3, '已识别合法协议帧。'
    elif total:
        level, conclusion = 2, '收到原始字节，尚未识别已知合法雷达帧。'
    else:
        level, conclusion = 0, '没有原始字节；串口识别状态请参阅现场环境检查。'
    summary['evidence_level'], summary['conclusion'] = level, conclusion
    plot_note = '无可显示的候选有效点，未生成扫描图。'
    if display:
        # Optional dependency: no package install needed for first capture/analysis.
        try:
            import matplotlib
            matplotlib.use('Agg')
            import matplotlib.pyplot as plt
            fig, ax = plt.subplots(figsize=(8, 8))
            ax.scatter([pt['distance_mm']*math.cos(math.radians(pt['angle_deg'])) for pt in display],
                       [pt['distance_mm']*math.sin(math.radians(pt['angle_deg'])) for pt in display], s=1)
            ax.set(xlabel='X (mm, provisional)', ylabel='Y (mm, provisional)',
                   title='DELTA 2C capture overlay; physical scale/direction unverified')
            ax.set_aspect('equal', adjustable='datalim')
            ax.grid(True)
            fig.savefig(out/'scan.png', dpi=150)
            plt.close(fig)
            plot_note = '已生成 scan.png，叠加该记录全部点；方向、零角、距离比例待实物核验。'
        except ImportError:
            plot_note = '已有候选有效点，当前环境缺少 matplotlib；可在安装有该库的电脑重放生成 scan.png。'
    summary['plot_note'] = plot_note
    (out/'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    level_text = '不适用（合成数据）' if synthetic else str(level)
    report = f'''# DELTA 2C 离线分析

结论：{conclusion}

- 证据层次：{level_text}；未知项不视为通过。
- 原始字节：{total}；SHA-256：`{digest.hexdigest()}`。
- 完整同步候选：{parser.stats['complete_candidates']}；校验失败：{parser.stats['checksum_failed_complete_candidates']}。
- 已知合法协议帧：{parser.stats['known_protocol_frames']}；转速帧：{parser.stats['speed_frame']}；测距帧：{parser.stats['measurement_frame']}。
- 测量点：{len(points)}；候选有效点：{len(valid)}。
- 尾部未完成候选字节：{parser.stats['trailing_incomplete_bytes']}，不自动计为传输错误。
- {plot_note}

校验失败分母为完整同步候选；重同步中可能出现重叠候选，不能据此估算硬件误码率。
角度采用区间中心插值、跨零展开；原始偏移、质量和距离保留在 points.csv，未裁剪 4 m 以上距离。
接收块时间是主机读取时刻，不是激光采样时间；纯 raw.bin 无法恢复精确帧间隔。

复现：`python3 tools/delta2c_analyze.py {args.raw}`

下一步：核对已知距离墙面/纸板及移动目标响应；只有转速帧时先核对实际转速、供电和测距状态。
'''
    (out/'report.md').write_text(report)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
