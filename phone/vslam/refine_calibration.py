#!/usr/bin/python3
"""Refine saved checkerboards, explicitly reject high-error views, and cross-validate."""
import json,re
from pathlib import Path
import cv2,numpy as np
cv2.setNumThreads(1)
root=Path.home()/'vslam';run=sorted((root/'runs').glob('calibration-*'))[-1]
initial=json.loads((run/'result.json').read_text());obj=np.zeros((54,3),np.float32);obj[:,:2]=np.mgrid[0:9,0:6].T.reshape(-1,2)
pts=[];names=[];rejected=[];size=tuple(initial['resolution'])
for i,file in enumerate(sorted(run.glob('*.jpg'))):
 if initial['per_view_rms'][i]>1.2:rejected.append({'image':file.name,'initial_rms':initial['per_view_rms'][i]});continue
 im=cv2.imread(str(file),0)
 ok,cs=cv2.findChessboardCornersSB(im,(9,6),cv2.CALIB_CB_NORMALIZE_IMAGE)
 if not ok:rejected.append({'image':file.name,'reason':'subpixel SB detection failed'});continue
 pts.append(cs);names.append(file.name)
if len(pts)<22:raise SystemExit('Not enough clean checkerboards')
flags=cv2.CALIB_FIX_K3
def fit(ids):return cv2.calibrateCamera([obj]*len(ids),[pts[i] for i in ids],size,None,None,flags=flags)
ids=list(range(len(pts)));train=[i for i in ids if i%5];holdout=[i for i in ids if not i%5]
_,Kt,Dt,_,_=fit(train);errors=[]
for i in holdout:
 ok,rv,tv=cv2.solvePnP(obj,pts[i],Kt,Dt)
 pr,_=cv2.projectPoints(obj,rv,tv,Kt,Dt);errors.append(float(np.sqrt(np.mean(np.sum((pts[i]-pr)**2,axis=2)))))
rms,K,D,rvs,tvs=fit(ids);change=float(max(abs(K[0,0]/Kt[0,0]-1),abs(K[1,1]/Kt[1,1]-1)))
accepted=bool(rms<1.2 and max(errors)<1.5 and change<.05 and .2*size[0]<K[0,0]<5*size[0])
result={'rms_pixels':rms,'views':len(pts),'resolution':size,'K':K.tolist(),'D':D.tolist(),'source_images':str(run),'selected_images':names,'rejected_images':rejected,'initial_rms_pixels':initial['rms_pixels'],'holdout_rms_pixels':errors,'holdout_mean_rms_pixels':float(np.mean(errors)),'focal_train_full_relative_change':change,'camera_name':'Maturo_CAM_1CDBD49798B0','camera_model':'OV3660','accepted':accepted,'note':'High-error views rejected using initial fit; holdout evaluated on retained clean images. Intrinsics only, arbitrary square units.'}
(run/'refined.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2),flush=True)
if not accepted:raise SystemExit('Refined calibration quality gate failed')
template=(root/'src/ORB_SLAM3/Examples/Monocular/TUM1.yaml').read_text()
values={'Camera1.fx':K[0,0],'Camera1.fy':K[1,1],'Camera1.cx':K[0,2],'Camera1.cy':K[1,2],'Camera1.k1':D.flat[0],'Camera1.k2':D.flat[1],'Camera1.p1':D.flat[2],'Camera1.p2':D.flat[3],'Camera1.k3':0.0,'Camera.width':size[0],'Camera.height':size[1],'Camera.RGB':0,'Camera.fps':15,'ORBextractor.nFeatures':1000}
for key,val in values.items():template=re.sub(r'^'+re.escape(key)+r':.*$',f'{key}: {val}',template,flags=re.M)
(root/'config/camera.yaml').write_text(template);(root/'config/calibration.json').write_text(json.dumps(result,indent=2))
