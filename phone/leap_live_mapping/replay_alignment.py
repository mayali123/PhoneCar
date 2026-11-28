"""Final-map replay geometry, independent of ROS and independent of scan matching.

Interpolate map->odom corrections at optimized trajectory nodes, then retain
recorded odom->base motion. Never fit a scan to a wall or change sensor stamps.
"""
from bisect import bisect_right
import math

def unit(q):
    norm = math.sqrt(sum(v*v for v in q))
    if not math.isfinite(norm) or norm < 1e-10:
        raise ValueError('Invalid quaternion')
    return tuple(v/norm for v in q)

def mul(a, b):
    x,y,z,w = a
    X,Y,Z,W = b
    return (w*X+x*W+y*Z-z*Y, w*Y-x*Z+y*W+z*X,
            w*Z+x*Y-y*X+z*W, w*W-x*X-y*Y-z*Z)

def rotate(q, v):
    out = mul(mul(q, (*v, 0.)), (-q[0], -q[1], -q[2], q[3]))
    return out[:3]

def compose(a, b):
    t = rotate(a[1], b[0])
    return (tuple(x+y for x,y in zip(a[0], t)), unit(mul(a[1], b[1])))

def inverse(a):
    q = (-a[1][0], -a[1][1], -a[1][2], a[1][3])
    return (rotate(q, tuple(-v for v in a[0])), q)

def slerp(a, b, ratio):
    dot = sum(x*y for x,y in zip(a,b))
    if dot < 0:
        b = tuple(-v for v in b)
        dot = -dot
    if dot > .9995:
        return unit(tuple(x+(y-x)*ratio for x,y in zip(a,b)))
    angle = math.acos(max(-1.,min(1.,dot)))
    sa = math.sin((1-ratio)*angle)/math.sin(angle)
    sb = math.sin(ratio*angle)/math.sin(angle)
    return unit(tuple(sa*x+sb*y for x,y in zip(a,b)))

class Poses:
    def __init__(self, values):
        self.values = sorted(values, key=lambda v:v[0])
        self.times = [v[0] for v in self.values]
        if len(self.times)<2 or any(a>=b for a,b in zip(self.times,self.times[1:])):
            raise ValueError('Pose samples must have unique increasing timestamps')

    def at(self, ns, *, clamp=False):
        if ns < self.times[0] or ns > self.times[-1]:
            if not clamp:
                raise ValueError('Timestamp outside pose support')
            return self.values[0 if ns < self.times[0] else -1][1]
        i = min(bisect_right(self.times, ns)-1, len(self.times)-2)
        ratio = (ns-self.times[i])/(self.times[i+1]-self.times[i])
        a,b = self.values[i][1],self.values[i+1][1]
        return (tuple(x+(y-x)*ratio for x,y in zip(a[0],b[0])), slerp(a[1],b[1],ratio))

def projected(a):
    x,y,z,w = a[1]
    yaw = math.atan2(2*(w*z+x*y),1-2*(y*y+z*z))
    return ((a[0][0],a[0][1],0.), (0.,0.,math.sin(yaw/2),math.cos(yaw/2)))

def corrections(trajectory, odometry, base_to_tracking):
    odom = Poses(odometry)
    result = []
    for node in trajectory:
        t = node['t_ns']
        if not odom.times[0] <= t <= odom.times[-1]:
            continue
        global_tracking = ((node['x'],node['y'],node['z']),unit(node['q']))
        odom_tracking = compose(odom.at(t),base_to_tracking)
        # Preserve the optimized tracking orientation, including gravity
        # alignment. Projecting this correction to yaw would discard real
        # pitch/roll information from the final trajectory.
        result.append((t,compose(global_tracking,inverse(odom_tracking))))
    return Poses(result)
