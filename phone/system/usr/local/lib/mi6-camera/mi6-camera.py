#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Touch-friendly IMX386 software preview and JPEG capture for Ubuntu sagit."""
import datetime
import fcntl
import os
import re
from pathlib import Path
import struct
import subprocess
import threading

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('GdkPixbuf', '2.0')
gi.require_foreign('cairo')
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango


class Camera(Gtk.Application):
    def __init__(self):
        super().__init__(application_id='org.mi6.IMX386Camera', flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.proc = None
        self.generation = 0
        self.latest = None
        self.pixbuf = None
        self.photo_pending = False
        self.proc_lock = threading.Lock()
        self.setup_lock = threading.Lock()
        self.has_lens = False
        self.focusing = False

    def do_activate(self):
        if hasattr(self, 'win'):
            self.win.present()
            return
        runtime = Path(os.environ.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}'))
        self.lock = (runtime / 'mi6-imx386-camera.lock').open('a')
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.quit()
            return
        self.win = Gtk.ApplicationWindow(application=self, title='小米 6 相机')
        self.win.set_default_size(360, 640)
        self.win.connect('delete-event', self.close)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_border_width(10)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(box)
        self.win.add(scroll)
        header = Gtk.HeaderBar(title='后置 IMX386', show_close_button=True)
        self.win.set_titlebar(header)
        self.mode = Gtk.ComboBoxText()
        self.mode.append('2016', '3 MP · 流畅预览')
        self.mode.append('4032', '12 MP · 照片优先')
        self.mode.set_active_id('2016')
        box.pack_start(self.mode, False, False, 0)
        # DrawingArea has no intrinsic image size that can prevent the window
        # shrinking after rotation or a display-scale change.
        self.image = Gtk.DrawingArea()
        self.image.set_size_request(1, 120)
        self.image.set_hexpand(True)
        self.image.set_vexpand(True)
        box.pack_start(self.image, True, True, 0)
        self.image.connect('draw', self.draw_preview)
        self.status = Gtk.Label(label='正在启动主摄…')
        self.status.set_line_wrap(True)
        self.status.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.status.set_width_chars(1)
        box.pack_start(self.status, False, False, 0)
        self.shutter = Gtk.Button(label='拍照')
        self.shutter.set_size_request(-1, 64)
        self.shutter.set_sensitive(False)
        self.shutter.connect('clicked', self.take_photo)
        self.focus_button = Gtk.Button(label='自动对焦')
        self.focus_button.set_size_request(-1, 48)
        self.focus_button.set_sensitive(False)
        self.focus_button.connect('clicked', self.refocus)
        capture_row = Gtk.Box(spacing=8, homogeneous=True)
        for button in (self.shutter, self.focus_button):
            button.set_size_request(-1, 56)
            capture_row.pack_start(button, True, True, 0)
        box.pack_start(capture_row, False, False, 0)
        row = Gtk.Box(spacing=8, homogeneous=True)
        retry = Gtk.Button(label='重新启动相机')
        retry.connect('clicked', lambda *_: self.start())
        folder = Gtk.Button(label='打开照片')
        folder.connect('clicked', self.open_photos)
        retry.set_size_request(-1, 48)
        folder.set_size_request(-1, 48)
        row.pack_start(retry, True, True, 0)
        row.pack_start(folder, True, True, 0)
        box.pack_start(row, False, False, 0)
        note = Gtk.Label(label='实验版 · 软件曝光、白平衡与对比度对焦')
        note.set_line_wrap(True)
        note.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        note.set_width_chars(1)
        box.pack_start(note, False, False, 0)
        self.mode.connect('changed', lambda *_: self.start())
        self.win.maximize()
        self.win.show_all()
        # The preview itself produces no keyboard/touch events. Keep GNOME
        # from blanking the display while the camera window is running.
        self.idle_cookie = self.inhibit(self.win, Gtk.ApplicationInhibitFlags.IDLE,
                                        '相机预览期间保持屏幕亮起')
        GLib.timeout_add(100, self.update)
        self.start()

    @staticmethod
    def photo_dir():
        root = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or str(Path.home() / 'Pictures')
        path = Path(root) / 'Camera'
        path.mkdir(parents=True, exist_ok=True)
        return path

    def stop(self):
        with self.proc_lock:
            self.generation += 1
            proc, self.proc = self.proc, None
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)
        self.latest = None
        self.photo_pending = False

    def start(self):
        self.stop()
        self.shutter.set_sensitive(False)
        self.focus_button.set_sensitive(False)
        self.status.set_text('正在启动主摄…')
        width = int(self.mode.get_active_id())
        height = 1508 if width == 2016 else 3016
        generation = self.generation
        threading.Thread(target=self.capture, args=(generation, width, height), daemon=True).start()

    @staticmethod
    def read_exact(stream, size):
        chunks = bytearray()
        while len(chunks) < size:
            b = stream.read(size - len(chunks))
            if not b:
                raise EOFError('相机采集已停止')
            chunks.extend(b)
        return bytes(chunks)

    def capture(self, generation, width, height):
        proc = None
        try:
            topology = subprocess.check_output(['media-ctl', '-p'], text=True, timeout=5)
            sensors = re.findall(r'^- entity \d+: (imx386 \d+-001a) \(', topology, re.MULTILINE)
            if len(sensors) != 1:
                raise RuntimeError('未检测到 IMX386，请检查相机内核和模块')
            sensor = sensors[0]
            # Enabling another I2C controller (e.g. the speaker amplifier)
            # changes adapter numbers. Resolve the actual media entity.
            lens_entity = 'ak7371 ' + sensor.split()[1].replace('-001a', '-000c')
            # All media nodes are accessible through the normal video group.
            commands = [['media-ctl', '-r']]
            for a, b in [('msm_csiphy0', 'msm_csid0'), ('msm_csid0', 'msm_ispif0'), ('msm_ispif0', 'msm_vfe0_rdi0')]:
                commands.append(['media-ctl', '-l', f'"{a}":1 -> "{b}":0 [1]'])
            for entity in [sensor, 'msm_csiphy0', 'msm_csid0', 'msm_ispif0', 'msm_vfe0_rdi0']:
                commands.append(['media-ctl', '-V', f'"{entity}":0 [fmt:SRGGB10_1X10/{width}x{height} field:none]'])
            with self.setup_lock:
                for command in commands:
                    if generation != self.generation:
                        return
                    subprocess.run(command, check=True, capture_output=True, timeout=5)
            subdev = subprocess.check_output(['media-ctl', '-e', sensor], text=True, timeout=5).strip()
            lens = subprocess.run(['media-ctl', '-e', lens_entity], capture_output=True,
                                  text=True, timeout=5)
            self.has_lens = lens.returncode == 0 and bool(lens.stdout.strip())
            helper = Path(__file__).resolve().with_name('mi6-camera-capture')
            if not helper.exists():
                helper = Path('/usr/local/libexec/mi6-camera-capture')
            if generation != self.generation:
                return
            log_dir = Path(GLib.get_user_cache_dir()) / 'mi6-camera'
            log_dir.mkdir(parents=True, exist_ok=True)
            with (log_dir / 'capture.log').open('a') as log:
                with self.proc_lock:
                    if generation != self.generation:
                        return
                    command = [str(helper), str(width), str(height), subdev]
                    if self.has_lens:
                        command.append(lens.stdout.strip())
                    proc = subprocess.Popen(command,
                                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log)
                    self.proc = proc
                while generation == self.generation:
                    magic, kind, w, h, size, seq, exposure = struct.unpack('<4s6I', self.read_exact(proc.stdout, 28))
                    if magic != b'MI6F' or kind not in (1, 2) or size != w*h*3 or not (0 < size <= 4032*3016*3):
                        raise RuntimeError('相机帧格式错误')
                    data = self.read_exact(proc.stdout, size)
                    if generation != self.generation:
                        break
                    if kind == 2:
                        GLib.idle_add(self.save_photo, generation, w, h, data)
                    else:
                        self.latest = (generation, w, h, data, seq, exposure)
        except Exception as exc:
            if generation == self.generation:
                GLib.idle_add(self.failed, generation, str(exc))
        finally:
            if proc and proc.poll() is None:
                proc.terminate()

    def failed(self, generation, message):
        if generation == self.generation:
            self.status.set_text(message + '。可点击“重新启动相机”。')
            self.shutter.set_sensitive(False)
            self.focus_button.set_sensitive(False)
        return False

    @staticmethod
    def make_pixbuf(w, h, data):
        return GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, False, 8, w, h, w*3)

    def update(self):
        frame, self.latest = self.latest, None
        if frame and frame[0] == self.generation:
            _, w, h, data, _, exposure = frame
            self.focusing = bool(exposure & 0x80000000)
            self.pixbuf = self.make_pixbuf(w, h, data)
            self.paint()
            self.shutter.set_sensitive(not self.photo_pending and not self.focusing)
            self.focus_button.set_sensitive(self.has_lens and not self.focusing)
            if not self.photo_pending and not getattr(self, 'saved_until', 0) > GLib.get_monotonic_time():
                self.status.set_text('自动对焦中，请保持手机稳定…' if self.focusing else
                                     '后置主摄预览 · 自动曝光' + (' · 可点按自动对焦' if self.has_lens else ' · 未加载对焦驱动'))
        return True

    def paint(self):
        self.image.queue_draw()

    def draw_preview(self, widget, context):
        context.set_source_rgb(.07, .07, .07)
        context.paint()
        if not self.pixbuf:
            return False
        width, height = widget.get_allocated_width(), widget.get_allocated_height()
        pw, ph = self.pixbuf.get_width(), self.pixbuf.get_height()
        scale = min(width/pw, height/ph)
        context.translate((width-pw*scale)/2, (height-ph*scale)/2)
        context.scale(scale, scale)
        Gdk.cairo_set_source_pixbuf(context, self.pixbuf, 0, 0)
        context.paint()
        return False

    def take_photo(self, *_):
        if self.proc and self.proc.poll() is None and not self.photo_pending:
            try:
                self.proc.stdin.write(b's')
                self.proc.stdin.flush()
                self.photo_pending = True
                self.shutter.set_sensitive(False)
                self.status.set_text('正在保存照片…')
            except OSError as exc:
                self.failed(self.generation, str(exc))

    def open_photos(self, *_):
        photos = sorted(self.photo_dir().glob('*.jpg'))
        if not photos:
            self.status.set_text('还没有照片，请先拍照。')
            return
        try:
            Gio.AppInfo.launch_default_for_uri(photos[-1].as_uri(), None)
        except Exception as exc:
            self.status.set_text('照片查看器无法启动：' + str(exc))

    def refocus(self, *_):
        if self.proc and self.proc.poll() is None and self.has_lens and not self.focusing:
            try:
                self.proc.stdin.write(b'f')
                self.proc.stdin.flush()
                self.focusing = True
                self.focus_button.set_sensitive(False)
                self.shutter.set_sensitive(False)
                self.status.set_text('自动对焦中，请保持手机稳定…')
            except OSError as exc:
                self.failed(self.generation, str(exc))

    def save_photo(self, generation, w, h, data):
        if generation != self.generation:
            return False
        try:
            path = self.photo_dir() / ('IMX386_' + datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.jpg')
            self.make_pixbuf(w, h, data).savev(str(path), 'jpeg', ['quality'], ['95'])
            self.status.set_text('已保存：' + path.name)
            self.saved_until = GLib.get_monotonic_time() + 5_000_000
        except Exception as exc:
            self.status.set_text('照片保存失败：' + str(exc))
        self.photo_pending = False
        self.shutter.set_sensitive(True)
        return False

    def close(self, *_):
        self.stop()
        self.quit()
        return False

    def do_shutdown(self):
        self.stop()
        if getattr(self, 'idle_cookie', 0):
            self.uninhibit(self.idle_cookie)
            self.idle_cookie = 0
        Gtk.Application.do_shutdown(self)


if __name__ == '__main__':
    raise SystemExit(Camera().run())
