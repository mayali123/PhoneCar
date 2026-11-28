#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Small GTK photo viewer for the minimal Ubuntu phone desktop."""
import sys
from pathlib import Path
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('GdkPixbuf', '2.0')
gi.require_foreign('cairo')
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango


class Photos(Gtk.Application):
    def __init__(self):
        super().__init__(application_id='org.mi6.Photos', flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.path = None
        self.pixbuf = None

    def do_activate(self):
        if not hasattr(self, 'win'):
            self.win = Gtk.ApplicationWindow(application=self, title='照片')
            self.win.set_default_size(360, 640)
            self.header = Gtk.HeaderBar(title='照片', show_close_button=True)
            self.win.set_titlebar(self.header)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            box.set_border_width(8)
            self.win.add(box)
            self.canvas = Gtk.DrawingArea()
            self.canvas.set_hexpand(True)
            self.canvas.set_vexpand(True)
            self.canvas.connect('draw', self.draw)
            box.pack_start(self.canvas, True, True, 0)
            self.status = Gtk.Label()
            self.status.set_line_wrap(True)
            self.status.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            self.status.set_width_chars(1)
            self.status.set_selectable(True)
            box.pack_start(self.status, False, False, 0)
            row = Gtk.Box(spacing=8, homogeneous=True)
            self.previous = Gtk.Button(label='上一张')
            self.next = Gtk.Button(label='下一张')
            self.previous.connect('clicked', lambda *_: self.step(-1))
            self.next.connect('clicked', lambda *_: self.step(1))
            choose = Gtk.Button(label='选择照片')
            choose.connect('clicked', self.choose)
            for button in [self.previous, choose, self.next]:
                button.set_size_request(-1, 56)
                row.pack_start(button, True, True, 0)
            box.pack_start(row, False, False, 0)
            self.win.maximize()
            self.win.show_all()
        if not self.path:
            root = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or str(Path.home()/'Pictures')
            files = sorted((Path(root)/'Camera').glob('*.jpg'))
            if files:
                self.load(files[-1])
            else:
                self.status.set_text('还没有照片，点“选择照片”打开图片。')
                self.previous.set_sensitive(False)
                self.next.set_sensitive(False)
        self.win.present()

    def do_open(self, files, count, hint):
        self.do_activate()
        if files and files[0].get_path():
            self.load(Path(files[0].get_path()))

    def load(self, path):
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 1600, 1600, True)
            info, width, height = GdkPixbuf.Pixbuf.get_file_info(str(path))
            if not info:
                raise ValueError('无法识别图片格式')
            self.path = path
            self.pixbuf = pixbuf
            self.files = sorted(p for p in path.parent.iterdir()
                                if p.is_file() and p.suffix.lower() in ('.jpg', '.jpeg', '.png'))
            self.index = self.files.index(path)
            self.header.set_subtitle(f'{self.index+1} / {len(self.files)}')
            self.status.set_text(f'{path.name}\n{width} × {height}')
            self.previous.set_sensitive(self.index > 0)
            self.next.set_sensitive(self.index+1 < len(self.files))
            self.canvas.queue_draw()
        except Exception as exc:
            self.status.set_text('无法打开照片：' + str(exc))

    def draw(self, widget, context):
        context.set_source_rgb(.07, .07, .07)
        context.paint()
        if not self.pixbuf:
            return False
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        pw, ph = self.pixbuf.get_width(), self.pixbuf.get_height()
        scale = min(w/pw, h/ph)
        context.translate((w-pw*scale)/2, (h-ph*scale)/2)
        context.scale(scale, scale)
        Gdk.cairo_set_source_pixbuf(context, self.pixbuf, 0, 0)
        context.paint()
        return False

    def step(self, direction):
        if self.path and 0 <= self.index+direction < len(self.files):
            self.load(self.files[self.index+direction])

    def choose(self, *_):
        dialog = Gtk.FileChooserDialog(title='选择照片', transient_for=self.win,
                                       action=Gtk.FileChooserAction.OPEN)
        dialog.add_buttons('取消', Gtk.ResponseType.CANCEL, '打开', Gtk.ResponseType.OK)
        file_filter = Gtk.FileFilter()
        file_filter.set_name('照片')
        file_filter.add_mime_type('image/jpeg')
        file_filter.add_mime_type('image/png')
        dialog.add_filter(file_filter)
        dialog.set_default_size(360, 600)
        dialog.maximize()
        if self.path:
            dialog.set_current_folder(str(self.path.parent))
        if dialog.run() == Gtk.ResponseType.OK:
            self.load(Path(dialog.get_filename()))
        dialog.destroy()


if __name__ == '__main__':
    raise SystemExit(Photos().run(sys.argv))
