#!/usr/bin/python3
"""Collect varied checkerboard views and calibrate the actual stream resolution."""
import argparse,json,socket,struct,time
from pathlib import Path
import cv2,numpy as np
p=argparse.ArgumentParser();p.add_argument('--seconds',type=int,default=180);p.add_argument('--socket',default=str(Path.home()/'vslam/camera.sock'));a=p.parse_args()
root=Path.home()/'vslam';run=root/'runs'/time.strftime('calibration-%Y%m%d-%H%M%S');run.mkdir(parents=True)
obj=np.zeros((54,3),np.float32);obj[:,:2]=np.mgrid[0:9,0:6].T.reshape(-1,2)
points=[];descriptors=[];seq=0;size=None;deadline=time.monotonic()+a.seconds
while time.monotonic()<deadline:
 try:
  with socket.socket(socket.AF_UNIX) as s:
   s.settimeout(12);s.connect(a.socket);s.sendall(struct.pack('<Q',seq))
   def read(n):
    out=b''
    while len(out)<n:
     b=s.recv(n-len(out))
     if not b:raise IOError('no frame')
     out+=b
    return out
   seq,stamp,n=struct.unpack('<QdI',read(20));jpeg=read(n)
  im=cv2.imdecode(np.frombuffer(jpeg,np.uint8),0);size=(im.shape[1],im.shape[0])
  ok,corners=cv2.findChessboardCorners(im,(9,6),cv2.CALIB_CB_ADAPTIVE_THRESH|cv2.CALIB_CB_NORMALIZE_IMAGE|cv2.CALIB_CB_FAST_CHECK)
  if ok:
   corners=cv2.cornerSubPix(im,corners,(7,7),(-1,-1),(cv2.TERM_CRITERIA_EPS+cv2.TERM_CRITERIA_MAX_ITER,30,.01))
   xy=corners[:,0,:]/np.array(size);area=cv2.contourArea(cv2.convexHull(xy.astype(np.float32)))
   desc=np.r_[xy.mean(0),np.sqrt(area),xy[8]-xy[0],xy[-1]-xy[0]]
   diverse=not descriptors or min(np.linalg.norm(desc-d) for d in descriptors)>.10
   if diverse and area>.035:
    points.append(corners);descriptors.append(desc);(run/f'{len(points):03d}.jpg').write_bytes(jpeg)
  status={'views':len(points),'board_detected':bool(ok),'seconds_left':max(0,int(deadline-time.monotonic())),'resolution':size}
  (root/'calibration-progress.json').write_text(json.dumps(status));print(json.dumps(status),flush=True)
  time.sleep(.65)
 except (OSError,ValueError) as e:print(str(e),flush=True);time.sleep(1)
if len(points)<18:raise SystemExit('Need at least 18 varied views; no camera configuration written')
rms,K,D,rvecs,tvecs=cv2.calibrateCamera([obj]*len(points),points,size,None,None,flags=cv2.CALIB_FIX_K3)
errors=[]
for i,pt in enumerate(points):
 projected,_=cv2.projectPoints(obj,rvecs[i],tvecs[i],K,D);errors.append(float(np.sqrt(np.mean(np.sum((pt-projected)**2,axis=2)))))
result={'rms_pixels':rms,'views':len(points),'resolution':size,'K':K.tolist(),'D':D.tolist(),'per_view_rms':errors,'source_images':str(run),'square_unit':'arbitrary; monocular intrinsics only','accepted':bool(rms<1.2 and max(errors)<2.5)}
(run/'result.json').write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)
if not result['accepted']:raise SystemExit('Reprojection error too high; retain images for inspection, no active configuration written')
template=(root/'src/ORB_SLAM3/Examples/Monocular/TUM1.yaml').read_text()
import re
values={'Camera1.fx':K[0,0],'Camera1.fy':K[1,1],'Camera1.cx':K[0,2],'Camera1.cy':K[1,2],'Camera1.k1':D.flat[0],'Camera1.k2':D.flat[1],'Camera1.p1':D.flat[2],'Camera1.p2':D.flat[3],'Camera1.k3':0.0,'Camera.width':size[0],'Camera.height':size[1],'Camera.RGB':0,'Camera.fps':15,'ORBextractor.nFeatures':1000}
for key,value in values.items():template=re.sub(r'^'+re.escape(key)+r':.*$',f'{key}: {value}',template,flags=re.M)
(root/'config/camera.yaml').write_text(template);(root/'config/calibration.json').write_text(json.dumps(result,indent=2))
