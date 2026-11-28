#!/usr/bin/python3
"""Single camera reader, latest-frame socket, and local preview. No recording by default."""
import argparse,json,socket,struct,threading,time,urllib.request,os
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
p=argparse.ArgumentParser();p.add_argument('--url',required=True);p.add_argument('--socket',default=str(Path.home()/'vslam/camera.sock'));p.add_argument('--port',type=int,default=8767);a=p.parse_args()
cv=threading.Condition();latest=None;count=0;error='starting';started=time.monotonic()
def reader():
 global latest,count,error
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
 while True:
  try:
   with op.open(a.url,timeout=8) as response:
    buf=b''
    while True:
     chunk=response.read1(65536)
     if not chunk:raise IOError('stream ended')
     buf+=chunk
     while True:
      start=buf.find(b'\xff\xd8');end=buf.find(b'\xff\xd9',max(0,start))
      if start<0 or end<0:break
      frame=buf[start:end+2];buf=buf[end+2:]
      with cv:
       count+=1;latest=(time.monotonic_ns(),time.monotonic(),frame);error='';cv.notify_all()
     if len(buf)>4000000:raise IOError('oversized JPEG')
  except Exception as exc:
   error=str(exc);time.sleep(2)
def fresh_frame_after(previous,timeout=9):
 with cv:
  ready=cv.wait_for(lambda:latest is not None and latest[0]>previous and time.monotonic()-latest[1]<3,timeout=timeout)
  return latest if ready else None
def client(c):
 try:
  c.settimeout(12);raw=b''
  while len(raw)<8:
   b=c.recv(8-len(raw))
   if not b:return
   raw+=b
  previous=struct.unpack('<Q',raw)[0]
  frame=fresh_frame_after(previous)
  if frame:
   seq,stamp,jpeg=frame;c.sendall(struct.pack('<QdI',seq,stamp,len(jpeg))+jpeg)
 except (OSError,ValueError):pass
 finally:c.close()
def server():
 path=Path(a.socket);path.unlink(missing_ok=True)
 with socket.socket(socket.AF_UNIX) as s:
  s.bind(str(path));os.chmod(path,0o600);s.listen(8)
  while True:
   c,_=s.accept();threading.Thread(target=client,args=(c,),daemon=True).start()
class HTTP(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def do_GET(self):
  if self.path.startswith('/frame.jpg'):
   with cv:frame=latest
   if not frame or time.monotonic()-frame[1]>=3:self.send_error(503,"Waiting for a fresh camera frame");return
   body=frame[2];ctype='image/jpeg'
   overlay=Path('/run/user/1000/mi6-vslam-preview.jpg')
   try:
    if time.time()-overlay.stat().st_mtime<2:body=overlay.read_bytes()
   except OSError:pass
  elif self.path=='/status':
   status={'source_url':a.url,'received_frames':count,'age_seconds':round(time.monotonic()-latest[1],3) if latest else None,'error':error,'timestamp_source':'phone monotonic receive time; not exposure time'}
   for key,name in [('slam','status.json'),('calibration','calibration-progress.json')]:
    try:status[key]=json.loads((Path.home()/'vslam'/name).read_text())
    except (OSError,ValueError):pass
   try:
    cal=json.loads((Path.home()/'vslam/config/calibration.json').read_text())
    status['calibration']={k:cal[k] for k in ['accepted','views','resolution','rms_pixels']}
   except (OSError,ValueError,KeyError):pass
   if 'slam' in status:
    status['slam_label']={0:'等待图像',1:'初始化',2:'正常跟踪',3:'短暂丢失',4:'跟踪丢失'}.get(status['slam']['state'],'未知')
    status['slam_age_seconds']=round(time.monotonic()-status['slam']['timestamp'],2) if status['slam'].get('mode')=='live' else None
   body=json.dumps(status).encode();ctype='application/json'
  else:
   body='''<!doctype html><meta name="viewport" content="width=device-width"><title>小车 VSLAM</title><style>body{background:#181818;color:white;font:18px sans-serif;margin:8px}img{width:100%;max-height:65vh;object-fit:contain}pre{white-space:pre-wrap}</style><h3>小车相机 · ORB-SLAM3</h3><img id="im"><pre id="st"></pre><script>let im=document.getElementById('im');function next(){im.src='/frame.jpg?t='+Date.now()}im.onload=()=>setTimeout(next,120);im.onerror=()=>setTimeout(next,1000);next();setInterval(()=>fetch('/status').then(x=>x.json()).then(x=>document.getElementById('st').textContent=JSON.stringify(x,null,2)),1000)</script>'''.encode();ctype='text/html; charset=utf-8'
  self.send_response(200);self.send_header('Content-Type',ctype);self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
threading.Thread(target=reader,daemon=True).start();threading.Thread(target=server,daemon=True).start()
ThreadingHTTPServer(('127.0.0.1',a.port),HTTP).serve_forever()
