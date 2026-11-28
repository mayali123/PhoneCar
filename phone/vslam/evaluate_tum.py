#!/usr/bin/python3
"""Sim(3)-aligned position ATE for monocular TUM trajectories; reports actual coverage."""
import argparse,json
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser();p.add_argument('run');p.add_argument('dataset');a=p.parse_args();run=Path(a.run);data=Path(a.dataset)
gt=np.loadtxt(data/'groundtruth.txt');est=np.loadtxt(run/'KeyFrameTrajectory.txt',ndmin=2)
if len(est)<10:raise SystemExit('Too few keyframes for trajectory validation')
ref=[];valid=[]
for row in est:
 i=int(np.argmin(abs(gt[:,0]-row[0])))
 if abs(gt[i,0]-row[0])<.02:valid.append(row[1:4]);ref.append(gt[i,1:4])
x=np.array(valid);y=np.array(ref)
if len(x)<10:raise SystemExit('Too few matched timestamps')
xc=x-x.mean(0);yc=y-y.mean(0);U,D,Vt=np.linalg.svd(yc.T@xc/len(x));S=np.eye(3);S[2,2]=np.linalg.det(U@Vt);R=U@S@Vt;scale=np.trace(np.diag(D)@S)/(xc**2).sum()*len(x);t=y.mean(0)-scale*R@x.mean(0);aligned=scale*x@R.T+t
err=np.linalg.norm(aligned-y,axis=1);summary=json.loads((run/'summary.json').read_text())
ratio=summary['tracked_frames']/summary['frames']
report={**summary,'dataset':'TUM RGB-D fr1/xyz; RGB monocular only','matched_keyframes':len(x),'alignment':'Sim(3), estimates scale from ground truth for evaluation only','alignment_scale':scale,'ate_rmse_m':float(np.sqrt(np.mean(err**2))),'ate_median_m':float(np.median(err)),'ate_max_m':float(max(err)),'tracked_fraction':ratio,'passed':bool(ratio>.7 and np.sqrt(np.mean(err**2))<.15 and len(x)>=10)}
(run/'evaluation.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2));raise SystemExit(0 if report['passed'] else 1)
