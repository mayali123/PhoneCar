#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Live phone IMU values and plots; samples stay in memory and are not recorded."""
import argparse
from collections import deque
import math
from pathlib import Path
import threading
import time

PERIOD = 0.05


class Source:
    """Independent sysfs reads; no claim that XYZ or accel/gyro form one packet."""
    def __init__(self, root=Path('/sys/bus/iio/devices')):
        self.root = Path(root)
        self.devices = {}

    def discover(self):
        found = {}
        for path in self.root.glob('iio:device*'):
            name = (path/'name').read_text().strip()
            if name == 'mi6-smgr-accel':
                found['accel'] = path
            elif name == 'mi6-smgr-gyro':
                found['anglvel'] = path
        if len(found) != 2:
            raise RuntimeError('未找到加速度计/陀螺仪，请检查 mi6-imu 服务')
        self.devices = found

    def read(self):
        if not self.devices:
            self.discover()
        start = time.monotonic_ns()
        values, stamps = [], []
        try:
            for kind in ('accel', 'anglvel'):
                before = time.monotonic_ns()
                path = self.devices[kind]
                scale = float((path/f'in_{kind}_scale').read_text())
                xyz = [int((path/f'in_{kind}_{axis}_raw').read_text()) * scale
                       for axis in 'xyz']
                if not all(math.isfinite(value) for value in xyz):
                    raise ValueError('传感器返回非有限数值')
                values.extend(xyz)
                stamps.append((before + time.monotonic_ns()) // 2)
        except (OSError, ValueError):
            self.devices = {}
            raise
        end = time.monotonic_ns()
        return ((start + end) // 2, *stamps, end - start, *values)


class Sampler:
    def __init__(self):
        self.source = Source()
        self.samples = deque(maxlen=600)
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.error = ''
        self.thread = threading.Thread(target=self.work, daemon=True)

    def work(self):
        while not self.stop_event.is_set():
            start = time.monotonic()
            try:
                sample = self.source.read()
                with self.lock:
                    self.samples.append(sample)
                    self.error = ''
            except (OSError, RuntimeError, ValueError) as exc:
                with self.lock:
                    self.error = str(exc)
            self.stop_event.wait(max(0, PERIOD - (time.monotonic() - start)))

    def close(self):
        self.stop_event.set()
        self.thread.join(timeout=3)


def graphical(args):
    import gi
    gi.require_version('Gtk', '3.0')
    from gi.repository import Gio, GLib, Gtk, Pango

    class Monitor(Gtk.Application):
        def __init__(self):
            super().__init__(application_id='org.mi6.IMUMonitor',
                             flags=Gio.ApplicationFlags.FLAGS_NONE)
            self.sampler = Sampler()
            self.stopped = False
            self.history = []

        def do_activate(self):
            if hasattr(self, 'win'):
                self.win.present()
                return
            self.win = Gtk.ApplicationWindow(application=self, title='小米 6 IMU')
            self.win.set_default_size(360, 640)
            self.win.set_titlebar(Gtk.HeaderBar(title='IMU · ICM20690', show_close_button=True))
            scroll = Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            self.win.add(scroll)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            box.set_border_width(14)
            scroll.add(box)
            self.status = Gtk.Label(label='正在读取真实传感器…', xalign=0)
            self.status.set_line_wrap(True)
            self.status.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            self.status.set_width_chars(1)
            box.pack_start(self.status, False, False, 0)
            self.numbers, self.plots = [], []
            for title, unit, offset in (('加速度', 'm/s²', 4), ('角速度', 'rad/s', 7)):
                heading = Gtk.Label(xalign=0)
                heading.set_markup(f'<b>{title}</b>  {unit}')
                box.pack_start(heading, False, False, 0)
                values = Gtk.Box(spacing=8, homogeneous=True)
                labels = []
                for axis, color in zip('XYZ', ('#d04b40', '#258650', '#326bc0')):
                    column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                    name = Gtk.Label()
                    name.set_markup(f'<b><span foreground="{color}">{axis}</span></b>')
                    number = Gtk.Label(label='—')
                    column.pack_start(name, False, False, 0)
                    column.pack_start(number, False, False, 0)
                    values.pack_start(column, True, True, 0)
                    labels.append(number)
                self.numbers.append(labels)
                box.pack_start(values, False, False, 0)
                plot = Gtk.DrawingArea()
                plot.set_size_request(240, 155)
                plot.connect('draw', self.draw, offset)
                self.plots.append(plot)
                box.pack_start(plot, False, False, 0)
            self.norm = Gtk.Label(xalign=0)
            self.norm.set_line_wrap(True)
            self.norm.set_width_chars(1)
            box.pack_start(self.norm, False, False, 0)
            note = Gtk.Label(label='原始传感器坐标 · 曲线显示最近 15 秒\n'
                             '仅实时显示，关闭后不保留采样数据。\n'
                             '当前上限 20 Hz，尚未与相机同步。', xalign=0)
            note.set_line_wrap(True)
            note.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            note.set_width_chars(1)
            box.pack_start(note, False, False, 0)
            self.win.connect('delete-event', self.close)
            self.win.maximize()
            self.win.show_all()
            self.inhibit(self.win, Gtk.ApplicationInhibitFlags.IDLE, '观察 IMU 实时曲线')
            self.sampler.thread.start()
            GLib.timeout_add(100, self.refresh)
            if args.duration:
                GLib.timeout_add(int(args.duration*1000), self.close)

        def refresh(self):
            if self.stopped:
                return False
            with self.sampler.lock:
                self.history = list(self.sampler.samples)
                error = self.sampler.error
            if self.history:
                recent = self.history[-1]
                window = [s for s in self.history if recent[0]-s[0] <= 3_000_000_000]
                hz = ((len(window)-1)*1e9/(window[-1][0]-window[0][0])) if len(window)>1 else 0
                age = (time.monotonic_ns()-recent[0])/1e9
                self.status.set_text(error or f'读取 {hz:.1f} Hz · 数据距今 {age:.1f} 秒')
                for labels, offset in zip(self.numbers, (4, 7)):
                    for label, value in zip(labels, recent[offset:offset+3]):
                        label.set_markup(f'<span font="Monospace 14">{value:+.3f}</span>')
                norm = math.sqrt(sum(value*value for value in recent[4:7]))
                self.norm.set_text(f'|a| = {norm:.3f} m/s²（静止时通常接近 9.8）')
            else:
                self.status.set_text(error or '等待真实传感器数据…')
            for plot in self.plots:
                plot.queue_draw()
            return True

        def draw(self, widget, ctx, offset):
            width, height = widget.get_allocated_width(), widget.get_allocated_height()
            ctx.set_source_rgb(.965, .97, .98)
            ctx.paint()
            if not self.history:
                return False
            now = time.monotonic_ns()
            data = [s for s in self.history if now-s[0] <= 15_000_000_000]
            if not data:
                return False
            limit = max(10 if offset == 4 else .5,
                        max(abs(v) for s in data for v in s[offset:offset+3])*1.15)
            left, top, right, bottom = 43, 14, width-8, height-19
            ctx.set_font_size(10)
            for fraction in (-1, 0, 1):
                y = (top+bottom)/2-fraction*(bottom-top)/2
                ctx.set_source_rgb(.79, .81, .84)
                ctx.move_to(left, y)
                ctx.line_to(right, y)
                ctx.stroke()
                ctx.set_source_rgb(.35, .38, .42)
                ctx.move_to(2, y+4)
                ctx.show_text(f'{fraction*limit:.1f}')
            ctx.move_to(left, height-4)
            ctx.show_text('-15 s')
            ctx.move_to(max(left, right-30), height-4)
            ctx.show_text('now')
            for axis, color in enumerate(((.82,.24,.20),(.12,.53,.31),(.18,.39,.77))):
                ctx.set_source_rgb(*color)
                ctx.set_line_width(1.5)
                previous = None
                for s in data:
                    x = right-(now-s[0])/15e9*(right-left)
                    y = (top+bottom)/2-s[offset+axis]/limit*(bottom-top)/2
                    if previous is None or s[0]-previous > 250_000_000:
                        ctx.move_to(x,y)
                    else:
                        ctx.line_to(x,y)
                    previous = s[0]
                ctx.stroke()
            return False

        def close(self, *_args):
            if not self.stopped:
                self.stopped = True
                self.sampler.close()
                self.quit()
            return False

        def do_shutdown(self):
            self.close()
            Gtk.Application.do_shutdown(self)

    return Monitor().run(['mi6-imu-monitor'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--duration', type=float, help='close after this many seconds')
    args = parser.parse_args()
    if args.duration is not None and (not math.isfinite(args.duration) or args.duration <= 0):
        parser.error('--duration must be finite and positive')
    return graphical(args)


if __name__ == '__main__':
    raise SystemExit(main())
