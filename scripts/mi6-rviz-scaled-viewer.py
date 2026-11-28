#!/usr/bin/env python3
"""Scaled SSH-only RViz display with bounded refresh and mouse queues."""
import argparse
import json
import socket
import time
import warnings
import cairo
import gi
from pathlib import Path
try:
    gi.require_foreign("cairo")
except ImportError:
    bundled = Path(__file__).resolve().parent.parent / "tools/rviz-remote/gtk-vnc/usr/lib/python3/dist-packages/gi"
    if bundled.is_dir():
        gi.__path__.append(str(bundled))
    gi.require_foreign("cairo")
gi.require_version('Gtk', '3.0')
gi.require_version('GtkVnc', '2.0')
gi.require_version('GVnc', '1.0')
from gi.repository import Gtk, GtkVnc, GVnc, Gdk, GLib, GdkPixbuf


class RemoteCanvas(Gtk.DrawingArea):
    """Decode with GVnc directly: GtkVnc.Display requests once per rectangle.

    A changed RViz view can contain hundreds of rectangles. Requesting another
    frame for every rectangle floods the server's input queue. Request at most
    30 times/sec, only after receiving damage. Pointer motion is latest-only;
    button/key transitions are sent immediately and never dropped.
    """
    def __init__(self, port):
        super().__init__()
        self.conn = GVnc.Connection()
        self.fb = None
        self.dirty = False
        self.need_request = False
        self.last_request = 0.
        self.pending_pointer = None
        self.buttons = 0
        self.pressed_keys = set()
        self.scroll_y = self.scroll_x = 0.
        self.rectangles = self.paints = self.requests = self.pointer_sent = 0
        self.status = 0
        self.connected = False
        self.set_can_focus(True)
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK |
                        Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK |
                        Gdk.EventMask.KEY_PRESS_MASK | Gdk.EventMask.KEY_RELEASE_MASK |
                        Gdk.EventMask.FOCUS_CHANGE_MASK)
        self.connect('draw', self.paint)
        self.connect('motion-notify-event', self.motion)
        self.connect('button-press-event', self.button)
        self.connect('button-release-event', self.button)
        self.connect('scroll-event', self.scroll)
        self.connect('key-press-event', self.key)
        self.connect('key-release-event', self.key)
        self.connect('focus-out-event', self.release)
        self.conn.connect('vnc-auth-choose-type', self.auth)
        self.conn.connect('vnc-initialized', self.initialized)
        self.conn.connect('vnc-framebuffer-update', self.update)
        self.conn.connect('vnc-desktop-resize', self.resize)
        self.conn.connect('vnc-cursor-changed', self.cursor)
        self.conn.connect('vnc-error', self.error)
        self.conn.connect('vnc-disconnected', lambda *_: Gtk.main_quit())
        # This endpoint is a local authenticated SSH forward, never public VNC.
        sock = socket.create_connection(('127.0.0.1', port), timeout=10)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(None)
        self.conn.open_fd(sock.detach())
        GLib.timeout_add(16, self.tick)

    def auth(self, conn, types):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DeprecationWarning)
            offered = [types.get_nth(i) for i in range(types.n_values)]
        if int(GVnc.ConnectionAuth.NONE) in offered:
            conn.set_auth_type(int(GVnc.ConnectionAuth.NONE))
        else:
            self.error(conn, 'Expected loopback SSH-only VNC authentication')
            conn.shutdown()

    def resize(self, conn, width, height):
        self.fb = GtkVnc.CairoFramebuffer.new(width, height, conn.get_pixel_format())
        conn.set_framebuffer(self.fb)
        self.dirty = True

    def initialized(self, conn):
        self.resize(conn, conn.get_width(), conn.get_height())
        conn.set_encodings([int(GVnc.ConnectionEncoding.TIGHT_JPEG6),
                            int(GVnc.ConnectionEncoding.TIGHT),
                            int(GVnc.ConnectionEncoding.COPY_RECT),
                            int(GVnc.ConnectionEncoding.RICH_CURSOR),
                            int(GVnc.ConnectionEncoding.LAST_RECT), 0])
        self.connected = True
        self.request(False)
        print('CONNECTED: latest-only mouse; bounded refresh; fixed framebuffer.', flush=True)

    def request(self, incremental=True):
        self.conn.framebuffer_update_request(incremental, 0, 0,
                                             self.conn.get_width(), self.conn.get_height())
        self.requests += 1
        self.last_request = time.monotonic()
        self.need_request = False

    def update(self, *_):
        self.rectangles += 1
        self.dirty = self.need_request = True

    def tick(self):
        if self.connected:
            self.flush_pointer()
            if self.dirty:
                self.queue_draw()
            if self.need_request and time.monotonic() - self.last_request >= 1/30:
                self.request()
        return True

    def transform(self):
        if not self.fb:
            return 1., 0., 0.
        width, height = self.conn.get_width(), self.conn.get_height()
        scale = min(self.get_allocated_width()/width, self.get_allocated_height()/height)
        return scale, (self.get_allocated_width()-width*scale)/2, (self.get_allocated_height()-height*scale)/2

    def paint(self, _, cr):
        cr.set_source_rgb(.08, .08, .08)
        cr.paint()
        if self.fb:
            scale, x, y = self.transform()
            cr.translate(x, y)
            cr.scale(scale, scale)
            cr.set_source_surface(self.fb.get_surface(), 0, 0)
            cr.get_source().set_filter(cairo.FILTER_BILINEAR)
            cr.paint()
            if self.dirty:
                self.paints += 1
                self.dirty = False
        return False

    def coordinates(self, event):
        scale, ox, oy = self.transform()
        return (max(0, min(self.conn.get_width()-1, int((event.x-ox)/scale))),
                max(0, min(self.conn.get_height()-1, int((event.y-oy)/scale))))

    def send_pointer(self, mask, x, y):
        if self.connected:
            self.conn.pointer_event(mask, x, y)
            self.pointer_sent += 1

    def flush_pointer(self):
        if self.pending_pointer:
            self.send_pointer(*self.pending_pointer)
            self.pending_pointer = None

    def motion(self, _, event):
        if self.connected:
            self.pending_pointer = (self.buttons, *self.coordinates(event))
        return True

    def button(self, _, event):
        if not self.connected or not 1 <= event.button <= 3:
            return False
        # GTK also emits 2BUTTON_PRESS/3BUTTON_PRESS; ordinary press already sent.
        if event.type not in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE):
            return True
        self.grab_focus()
        self.flush_pointer()
        bit = 1 << (event.button-1)
        if event.type == Gdk.EventType.BUTTON_PRESS:
            self.buttons |= bit
        else:
            self.buttons &= ~bit
        self.send_pointer(self.buttons, *self.coordinates(event))
        return True

    def scroll(self, _, event):
        if not self.connected:
            return False
        self.flush_pointer()
        x, y = self.coordinates(event)
        bits = {Gdk.ScrollDirection.UP: 8, Gdk.ScrollDirection.DOWN: 16,
                Gdk.ScrollDirection.LEFT: 32, Gdk.ScrollDirection.RIGHT: 64}
        steps = []
        if event.direction == Gdk.ScrollDirection.SMOOTH:
            ok, dx, dy = event.get_scroll_deltas()
            if not ok:
                return False
            self.scroll_y += dy
            self.scroll_x += dx
            for axis, negative, positive in (('scroll_y', 8, 16), ('scroll_x', 32, 64)):
                delta = getattr(self, axis)
                count = min(4, int(abs(delta)))
                steps += [positive if delta > 0 else negative] * count
                setattr(self, axis, delta - (count if delta > 0 else -count))
        elif event.direction in bits:
            steps.append(bits[event.direction])
        for bit in steps:
            self.send_pointer(self.buttons | bit, x, y)
            self.send_pointer(self.buttons, x, y)
        return True

    def key(self, _, event):
        if self.connected:
            pressed = event.type == Gdk.EventType.KEY_PRESS
            self.conn.key_event(pressed, event.keyval, 0)
            if pressed:
                self.pressed_keys.add(event.keyval)
            else:
                self.pressed_keys.discard(event.keyval)
        return True

    def release(self, *_):
        self.flush_pointer()
        if self.buttons:
            self.send_pointer(0, self.conn.get_width()//2, self.conn.get_height()//2)
            self.buttons = 0
        for keyval in self.pressed_keys:
            self.conn.key_event(False, keyval, 0)
        self.pressed_keys.clear()
        return False

    def cursor(self, _, cursor):
        # Some GI versions expose Cursor.get_data() without its buffer length.
        # Keep a local cursor rather than copy an undersized introspection array.
        if self.get_window():
            self.get_window().set_cursor(Gdk.Cursor.new_from_name(self.get_display(), 'default'))

    def error(self, _, message):
        if message != 'Server closed the connection':
            self.status = 1
        print('VNC error: ' + message, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port', type=int, required=True)
    p.add_argument('--fullscreen', action='store_true')
    p.add_argument('--stats', action='store_true')
    a = p.parse_args()
    window = Gtk.Window(title='Mi6 RViz2 — 流畅显示（F11 切换全屏，Ctrl+Q 关闭）')
    window.set_default_size(1280, 720)
    display = RemoteCanvas(a.port)
    window.add(display)
    def key(_, event):
        if event.keyval == Gdk.KEY_F11:
            if window.get_window().get_state() & Gdk.WindowState.FULLSCREEN:
                window.unfullscreen()
            else:
                window.fullscreen()
            return True
        if event.state & Gdk.ModifierType.CONTROL_MASK and event.keyval in (Gdk.KEY_q, Gdk.KEY_Q):
            Gtk.main_quit()
            return True
        return False
    def report():
        print(json.dumps({'rfb_rectangles_5s': display.rectangles,
                          'client_paints_5s': display.paints,
                          'refresh_requests_5s': display.requests,
                          'pointer_events_5s': display.pointer_sent}), flush=True)
        display.rectangles = display.paints = display.requests = display.pointer_sent = 0
        return True
    window.connect('delete-event', lambda *_: Gtk.main_quit())
    window.connect('key-press-event', key)
    window.show_all()
    if a.fullscreen:
        window.fullscreen()
    if a.stats:
        GLib.timeout_add_seconds(5, report)
    try:
        Gtk.main()
    finally:
        display.release()
        display.conn.shutdown()
    return display.status


if __name__ == '__main__':
    raise SystemExit(main())
