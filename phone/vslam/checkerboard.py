#!/usr/bin/python3
"""Display a 9x6 inner-corner board. Escape closes. No pixel scaling assumed."""
import gi
from pathlib import Path
try:
 gi.require_foreign("cairo")
except ImportError:
 gi.__path__.append(str(Path(__file__).resolve().parents[1]/"tools/rviz-remote/gtk-vnc/usr/lib/python3/dist-packages/gi"))
 gi.require_foreign("cairo")
gi.require_version('Gtk','3.0')
from gi.repository import Gtk,Gdk
class Board(Gtk.DrawingArea):
 def __init__(self):
  super().__init__();self.connect('draw',self.draw)
 def draw(self,w,cr):
  width,height=self.get_allocated_width(),self.get_allocated_height()
  cr.set_source_rgb(1,1,1);cr.paint()
  size=int(min((width-160)/10,(height-160)/7));x=(width-size*10)//2;y=(height-size*7)//2
  cr.set_source_rgb(0,0,0)
  for j in range(7):
   for i in range(10):
    if (i+j)%2==0:cr.rectangle(x+i*size,y+j*size,size,size);cr.fill()
  cr.set_font_size(23);cr.move_to(30,35);cr.show_text('Camera calibration: 9 x 6 inner corners. Esc: close')
w=Gtk.Window(title='小车相机标定棋盘格');w.add(Board());w.connect('destroy',Gtk.main_quit)
w.connect('key-press-event',lambda w,e:w.destroy() if e.keyval==Gdk.KEY_Escape else False)
w.set_default_size(1050,800);w.show_all();Gtk.main()
