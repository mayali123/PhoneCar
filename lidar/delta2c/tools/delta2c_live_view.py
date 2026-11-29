#!/usr/bin/env python3
"""Local Qt point-cloud viewer; the phone serial reader is reached through SSH only."""
from collections import deque
import datetime as dt
import json
import math
from pathlib import Path
import sys
import time
from delta2c_settings import load_settings, stream_command

from PySide6.QtCore import QPointF, QProcess, QTimer, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox,
    QFileDialog, QHBoxLayout, QLabel, QMainWindow, QPushButton, QSpinBox,
    QVBoxLayout, QWidget)


class CloudCanvas(QWidget):
    def __init__(self):
        super().__init__()
        self.range_m = 3.0
        self.rotation = 0
        self.mirror = False
        self.scans = []
        self.stale = False
        self.empty_message = '等待完整一圈点云…'
        self.hover = None
        self.screen_points = []
        self.zoom_callback = None
        self.setMinimumSize(640, 480)
        self.setMouseTracking(True)

    def geometry_values(self):
        return self.width()/2, self.height()/2, min(self.width()-110, self.height()-90)/2

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor('#101923'))
        cx, cy, radius = self.geometry_values()
        scale = radius/self.range_m
        font = QFont('Noto Sans CJK SC', 10)
        p.setFont(font)
        p.setPen(QPen(QColor('#2a3b4b'), 1))
        spacing = .25 if self.range_m <= 1 else .5 if self.range_m <= 2 else 1 if self.range_m <= 5 else 2 if self.range_m <= 10 else 5
        for i in range(1, int(self.range_m/spacing)+1):
            r = i*spacing*scale
            p.drawEllipse(QPointF(cx, cy), r, r)
            p.setPen(QColor('#8195a7'))
            p.drawText(QPointF(cx+7, cy-r+16), f'{i*spacing:g} m')
            p.setPen(QPen(QColor('#2a3b4b'), 1))
        p.setPen(QPen(QColor('#43576a'), 1))
        p.drawLine(QPointF(cx-radius, cy), QPointF(cx+radius, cy))
        p.drawLine(QPointF(cx, cy-radius), QPointF(cx, cy+radius))
        p.setPen(QColor('#9db0c0'))
        p.drawText(QPointF(cx+radius+8, cy+5), '+X')
        p.drawText(QPointF(cx+8, cy-radius-12), '+Y')
        p.setClipRect(18, 18, self.width()-36, self.height()-36)
        self.screen_points = []
        turn = math.radians(self.rotation)
        c, s = math.cos(turn), math.sin(turn)
        for i, scan in enumerate(self.scans):
            alpha = int(80+175*(i+1)/max(1, len(self.scans)))
            color = QColor('#8496a6') if self.stale else QColor('#59dfba')
            color.setAlpha(alpha)
            p.setPen(QPen(color, 3.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            polygon = QPolygonF()
            for point in scan:
                x, y = point[:2]
                if self.mirror:
                    x = -x
                x, y = c*x-s*y, s*x+c*y
                sx, sy = cx+x*scale, cy-y*scale
                if 18 <= sx <= self.width()-18 and 18 <= sy <= self.height()-18:
                    polygon.append(QPointF(sx, sy))
                    self.screen_points.append((sx, sy, point))
            p.drawPoints(polygon)
        p.setClipping(False)
        p.setPen(QPen(QColor('#f5bc64'), 2))
        p.drawEllipse(QPointF(cx, cy), 5, 5)
        p.drawLine(QPointF(cx-10, cy), QPointF(cx+10, cy))
        p.drawLine(QPointF(cx, cy-10), QPointF(cx, cy+10))
        p.setPen(QColor('#9db0c0'))
        p.drawText(20, self.height()-18, '滚轮缩放 · 悬停查看测点距离 · 原点为雷达')
        if not self.scans:
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.empty_message)
        if self.hover is not None:
            nearest = min(self.screen_points, key=lambda x: (x[0]-self.hover.x())**2+(x[1]-self.hover.y())**2, default=None)
            if nearest and (nearest[0]-self.hover.x())**2+(nearest[1]-self.hover.y())**2 < 225:
                sx, sy, point = nearest
                p.setPen(QPen(QColor('#ffd681'), 2))
                p.drawEllipse(QPointF(sx, sy), 7, 7)
                text = f'测点 {point[3]:.3f} m   角度 {point[4]:.1f}°   质量 {point[2]}'
                p.fillRect(18, 15, 455, 34, QColor('#192735'))
                p.drawText(28, 39, text)

    def mouseMoveEvent(self, event):
        self.hover = event.position()
        self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def wheelEvent(self, event):
        if self.zoom_callback:
            self.zoom_callback(self.range_m*(.85 if event.angleDelta().y() > 0 else 1/.85))


class Window(QMainWindow):
    def __init__(self, args):
        super().__init__()
        self.args = args
        self.base = Path(__file__).resolve().parents[1]
        (self.base/'runs').mkdir(exist_ok=True)
        self.demo = args.mode == 'demo'
        self.history = deque(maxlen=10)
        self.latest = None
        self.last_scan = None
        self.run_dir = ''
        self.stdout_buffer = bytearray()
        self.stderr_buffer = ''
        self.closing = False
        self.stopping = False
        self.paused = False
        self.failed = False
        self.setWindowTitle('DELTA 2C · 模拟演示（无硬件）' if self.demo else 'DELTA 2C · 实时二维点云')
        self.resize(1120, 900)
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(22, 18, 22, 16)
        layout.setSpacing(12)
        top = QHBoxLayout()
        title = QLabel('DELTA 2C  模拟点云' if self.demo else 'DELTA 2C  实时点云')
        title.setStyleSheet('font-size:24px;font-weight:600;color:#e8f0f6')
        top.addWidget(title)
        top.addStretch()
        self.connect_button = QPushButton('连接')
        self.connect_button.clicked.connect(self.start)
        top.addWidget(self.connect_button)
        self.stop_button = QPushButton('停止')
        self.stop_button.clicked.connect(self.stop)
        self.stop_button.setEnabled(False)
        top.addWidget(self.stop_button)
        layout.addLayout(top)
        self.status = QLabel('准备连接手机')
        self.status.setWordWrap(True)
        self.status.setStyleSheet('color:#9db0c0')
        layout.addWidget(self.status)
        metrics = QHBoxLayout()
        self.metric_labels = {}
        for key, name in [('speed', '转速'), ('points', '当前圈有效点'), ('rate', '采样点 / 秒'), ('frames', '测距帧 / 校验失败')]:
            if self.demo:
                name = {'speed': '演示刷新率', 'points': '演示点 / 圈', 'rate': '生成点 / 秒', 'frames': '演示圈数'}[key]
            card = QWidget()
            card.setStyleSheet('background:#1c2a38;border-radius:8px')
            box = QVBoxLayout(card)
            box.setContentsMargins(14, 10, 14, 10)
            label = QLabel(name)
            label.setStyleSheet('color:#9db0c0;font-size:14px')
            value = QLabel('—')
            value.setStyleSheet('color:#e8f0f6;font-size:23px;font-weight:600')
            box.addWidget(label)
            box.addWidget(value)
            self.metric_labels[key] = value
            metrics.addWidget(card)
        layout.addLayout(metrics)
        controls = QHBoxLayout()
        self.pause_button = QPushButton('暂停画面')
        self.pause_button.setCheckable(True)
        self.pause_button.toggled.connect(self.pause)
        controls.addWidget(self.pause_button)
        clear = QPushButton('清空')
        clear.clicked.connect(self.clear)
        controls.addWidget(clear)
        controls.addSpacing(12)
        controls.addWidget(QLabel('显示半径'))
        self.range_box = QDoubleSpinBox()
        self.range_box.setRange(.25, 20)
        self.range_box.setValue(3)
        self.range_box.setSingleStep(.5)
        self.range_box.setSuffix(' m')
        self.range_box.valueChanged.connect(self.change_view)
        controls.addWidget(self.range_box)
        controls.addWidget(QLabel('叠加'))
        self.trails = QComboBox()
        for label, value in [('最新一圈', 1), ('最近三圈', 3), ('最近十圈', 10)]:
            self.trails.addItem(label, value)
        self.trails.currentIndexChanged.connect(self.render_cloud)
        controls.addWidget(self.trails)
        controls.addStretch()
        save = QPushButton('保存图片')
        save.clicked.connect(self.save_image)
        controls.addWidget(save)
        layout.addLayout(controls)
        self.canvas = CloudCanvas()
        self.canvas.zoom_callback = lambda value: self.range_box.setValue(max(.25, min(20, value)))
        layout.addWidget(self.canvas, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(QLabel('旋转'))
        self.rotation = QSpinBox()
        self.rotation.setRange(-180, 180)
        self.rotation.setSingleStep(90)
        self.rotation.setSuffix('°')
        self.rotation.valueChanged.connect(self.change_view)
        bottom.addWidget(self.rotation)
        self.mirror = QCheckBox('左右镜像')
        self.mirror.toggled.connect(self.change_view)
        bottom.addWidget(self.mirror)
        bottom.addStretch()
        note = QLabel('模拟演示，无串口或硬件数据' if self.demo else '距离比例与方向待实物核对；暂停画面时仍在接收并保存数据')
        note.setStyleSheet('color:#9db0c0;font-size:13px')
        bottom.addWidget(note)
        layout.addLayout(bottom)
        self.statusBar().showMessage('模拟演示不访问串口，不生成硬件采集记录' if self.demo else '关闭窗口会停止接收并释放串口；原始记录路径连接后显示')
        self.process = QProcess(self)
        self.process.readyReadStandardOutput.connect(self.read_output)
        self.process.readyReadStandardError.connect(self.read_error)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.process_error)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_age)
        self.timer.start(250)
        if not getattr(args, 'no_autostart', False):
            QTimer.singleShot(200, self.start)

    def start(self):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            return
        self.history.clear()
        self.latest = self.last_scan = None
        self.stdout_buffer.clear()
        self.stderr_buffer = ''
        self.stopping = self.failed = False
        self.run_dir = ''
        self.canvas.empty_message = '等待完整一圈点云…'
        self.paused = False
        self.pause_button.setChecked(False)
        self.render_cloud()
        for label in self.metric_labels.values():
            label.setText('—')
        run = 'live_'+dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime('%Y%m%d_%H%M%S_%f')
        command = stream_command(self.args, run)
        self.status.setText('正在生成模拟场景（无硬件数据）…' if self.demo else '正在连接并等待完整一圈…')
        self.status.setStyleSheet('color:#9db0c0')
        self.connect_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.process.setWorkingDirectory(str(self.base))
        self.process.start(command[0], command[1:])

    def read_output(self):
        self.stdout_buffer.extend(bytes(self.process.readAllStandardOutput()))
        while b'\n' in self.stdout_buffer:
            line, _, remainder = self.stdout_buffer.partition(b'\n')
            self.stdout_buffer[:] = remainder
            if not line.strip():
                continue
            try:
                message = json.loads(line)
                self.message(message)
            except (ValueError, KeyError, TypeError) as exc:
                self.status.setText('数据格式异常：'+str(exc))
        if len(self.stdout_buffer) > 1024*1024:
            self.status.setText('数据流异常，已停止')
            self.stop()

    def message(self, msg):
        kind = msg['kind']
        if kind == 'started':
            self.run_dir = msg['run_dir']
            (self.base/'runs/latest_live_run.json').write_text(json.dumps(msg, ensure_ascii=False, indent=2))
            self.statusBar().showMessage('模拟演示不访问串口，不生成硬件采集记录' if self.demo else '原始记录：'+self.run_dir)
        elif kind == 'scan':
            self.latest = msg
            self.last_scan = time.monotonic()
            self.metric_labels['points'].setText(f"{msg['valid_points']} / {msg['points_total']}")
            self.metric_labels['frames'].setText(str(msg['sequence']) if self.demo else f"{msg['measurement_frames']:,} / {msg['checksum_errors']}")
            if msg.get('speed_hz') is not None:
                self.metric_labels['speed'].setText(f"{msg['speed_hz']:.2f} Hz")
            if not self.paused:
                self.history.append(msg['points'])
                self.render_cloud()
        elif kind == 'status':
            self.metric_labels['rate'].setText(f"{msg['point_rate']:,.0f}")
            if not self.demo:
                self.metric_labels['frames'].setText(f"{msg['measurement_frames']:,} / {msg['checksum_errors']}")
            if msg.get('speed_hz') is not None:
                self.metric_labels['speed'].setText(f"{msg['speed_hz']:.2f} Hz")
            if self.last_scan is None and not self.demo:
                self.status.setText(f"等待测距点云：已收 {msg['total_bytes']:,} 字节，转速帧 {msg['speed_frames']}，测距帧 {msg['measurement_frames']}")
                if msg['speed_frames'] and not msg['measurement_frames']:
                    self.canvas.empty_message = '当前只有转速帧，等待测距数据\n可检查实际转速和电机供电'
                    self.status.setStyleSheet('color:#f5bc64')
                    self.canvas.update()
            telemetry = {**msg, 'run_dir': self.run_dir, 'paused': self.paused,
                         'scan_sequence': self.latest['sequence'] if self.latest else 0,
                         'valid_points': self.latest['valid_points'] if self.latest else 0,
                         'scan_age_seconds': time.monotonic()-self.last_scan if self.last_scan else None}
            (self.base/'runs/live_view_status.json').write_text(json.dumps(telemetry, ensure_ascii=False, indent=2))
        elif kind == 'stopped':
            if msg.get('error'):
                self.failed = True
                self.status.setText('接收停止：'+msg['error'])
                self.status.setStyleSheet('color:#f5bc64')

    def read_error(self):
        self.stderr_buffer = (self.stderr_buffer+bytes(self.process.readAllStandardError()).decode('utf-8', 'replace'))[-6000:]

    def check_age(self):
        if self.process.state() == QProcess.ProcessState.NotRunning or self.stopping or self.failed:
            return
        if self.last_scan is not None:
            age = time.monotonic()-self.last_scan
            if self.paused:
                self.status.setText('模拟演示 · 画面已暂停' if self.demo else '画面已暂停 · 后台仍在接收和保存数据')
                self.status.setStyleSheet('color:#f5bc64')
            elif age > 2:
                self.status.setText(f'点云已 {age:.1f} 秒未更新 · 检查雷达供电、转动和 USB 连接')
                self.status.setStyleSheet('color:#f5bc64')
            else:
                self.status.setText('模拟演示 · 移动圆形障碍物与矩形边界 · 无硬件数据' if self.demo else f'实时接收中 · 最新一圈距今 {age:.1f} 秒 · 移动物体即可核对变化')
                self.status.setStyleSheet('color:#59dfba')
            self.canvas.stale = age > 2 or self.paused
            self.canvas.update()

    def render_cloud(self, *_):
        count = self.trails.currentData() or 1
        self.canvas.scans = list(self.history)[-count:]
        self.canvas.update()

    def change_view(self, *_):
        self.canvas.range_m = self.range_box.value()
        self.canvas.rotation = self.rotation.value()
        self.canvas.mirror = self.mirror.isChecked()
        self.canvas.update()

    def pause(self, paused):
        self.paused = paused
        self.pause_button.setText('继续画面' if paused else '暂停画面')
        if not paused and self.latest:
            self.history.clear()
            self.history.append(self.latest['points'])
            self.render_cloud()

    def clear(self):
        self.history.clear()
        self.render_cloud()

    def save_image(self):
        path, _ = QFileDialog.getSaveFileName(self, '保存当前点云', str(self.base/'runs/live_point_cloud.png'), 'PNG 图片 (*.png)')
        if path:
            self.canvas.grab().save(path, 'PNG')

    def stop(self):
        if self.process.state() == QProcess.ProcessState.NotRunning:
            return
        self.stopping = True
        self.status.setText('正在停止接收并保存原始记录…')
        self.process.write(b'stop\n')
        QTimer.singleShot(3000, self.terminate_if_stopping)

    def terminate_if_stopping(self):
        if self.stopping and self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.terminate()
            QTimer.singleShot(2000, self.kill_if_stopping)

    def kill_if_stopping(self):
        if self.stopping and self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()

    def process_error(self, _):
        self.failed = True
        self.status.setText('连接失败：'+self.process.errorString())

    def finished(self, code, _):
        self.read_output()
        self.read_error()
        self.canvas.stale = True
        self.canvas.update()
        self.connect_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        if not self.failed:
            if code and not self.stopping:
                self.status.setText('连接已断开：'+(self.stderr_buffer.strip()[-500:] or f'退出码 {code}'))
                self.status.setStyleSheet('color:#f5bc64')
            else:
                self.status.setText('已停止接收，串口已释放 · 点云保留在画面中')
                self.status.setStyleSheet('color:#9db0c0')
        if self.closing:
            self.close()

    def closeEvent(self, event):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.closing = True
            self.stop()
            event.ignore()
        else:
            event.accept()


def main():
    args = load_settings()
    app = QApplication(sys.argv[:1])
    app.setApplicationName('DELTA2C实时点云')
    app.setFont(QFont('Noto Sans CJK SC', 11))
    app.setStyleSheet('''
        QWidget {background:#14212d;color:#d6e1eb;font-size:15px;}
        QPushButton {background:#293d50;border:1px solid #3a5267;border-radius:6px;padding:7px 14px;}
        QPushButton:hover {background:#355168;}
        QPushButton:checked {background:#72552a;}
        QPushButton:disabled {color:#6b7d8e;background:#1c2a38;}
        QDoubleSpinBox,QSpinBox,QComboBox {background:#223445;border:1px solid #3a5267;border-radius:4px;padding:5px;}
        QStatusBar {color:#92a8b9;font-size:13px;}
    ''')
    window = Window(args)
    window.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
