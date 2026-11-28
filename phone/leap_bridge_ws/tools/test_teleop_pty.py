#!/usr/bin/env python3
"""Real ROS nodes + HTTP/WebSocket + fake MCU; never opens physical hardware."""
import argparse
import asyncio
from contextlib import suppress
import json
import os
from pathlib import Path
import pty
import signal
import struct
import subprocess
import sys
import tempfile
import time
import tty

import aiohttp
from test_ros_pty import encode
from leap_serial_bridge.protocol import checksum



class Rig:
    def __init__(self, tmp, port):
        self.tmp = Path(tmp); self.port = port; self.children = []; self.logs = []
        self.link = self.tmp/'serial'; self.frames = []; self.buffer = bytearray()
        self.telemetry_enabled = True; self.seq = 0; self.tasks = []
        self.master = self.slave = None
        self.rotate()
        self.serial_args = [sys.executable, '-m', 'leap_serial_bridge.node', '--ros-args',
             '-p', 'device:='+str(self.link), '-p', 'enable_control:=true', '-p', 'reconnect_seconds:=0.2']
        self.web_args = [sys.executable, '-m', 'leap_web_control.node', '--ros-args',
             '-p', 'bind:=127.0.0.1', '-p', 'port:='+str(port)]

    def rotate(self):
        for fd in (self.master, self.slave):
            if fd is not None:
                with suppress(OSError): os.close(fd)
        self.master, self.slave = pty.openpty(); os.set_blocking(self.master, False)
        tty.setraw(self.slave)  # No PTY terminal echo before the bridge opens it.
        next_link = self.tmp/'next'; next_link.symlink_to(os.ttyname(self.slave)); next_link.replace(self.link)
        self.buffer.clear()

    def spawn(self, name, args):
        log = (self.tmp/(name+'.log')).open('a'); self.logs.append(log)
        child = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT)
        self.children.append(child); return child

    async def simulate(self):
        step = 0
        while True:
            if self.telemetry_enabled and step % 5 == 0:
                ms = int(time.monotonic()*1000) % (2**32)
                messages = [(331, dict(time_usec=ms*1000, frame_id=21, child_frame_id=12,
                    q=[1., 0., 0., 0.], vx=0., vy=0., yawspeed=0.,
                    pose_covariance=[float('nan')]+[0.]*20, velocity_covariance=[float('nan')]+[0.]*20)),
                    (31, dict(time_boot_ms=ms, q1=1.)), (26, dict(time_boot_ms=ms, zacc=1000))]
                if step % 100 == 0:
                    messages.append((147, dict(voltages=[7800]+[65535]*9, battery_remaining=75)))
                for mid, fields in messages:
                    with suppress(OSError): os.write(self.master, encode(mid, fields, self.seq))
                    self.seq += 1
            with suppress(BlockingIOError, OSError):
                self.buffer.extend(os.read(self.master, 8192))
            while len(self.buffer) >= 12:
                if self.buffer[0] != 253:
                    del self.buffer[0]; continue
                size = self.buffer[1]+12
                if len(self.buffer) < size: break
                data = bytes(self.buffer[:size]); del self.buffer[:size]
                assert int.from_bytes(data[7:10], 'little') == 84
                assert checksum(data[1:-2]+bytes([143])) == int.from_bytes(data[-2:], 'little')
                fields = struct.unpack('<I11fHBBB', data[10:-2])
                assert fields[12:] == (1511, 1, 1, 8)
                self.frames.append((time.monotonic(), fields[4], fields[11]))
            step += 1
            await asyncio.sleep(.01)

    async def start(self):
        self.serial = self.spawn('serial', self.serial_args)
        self.web = self.spawn('web', self.web_args)
        self.tasks.append(asyncio.create_task(self.simulate()))

    async def close(self):
        for child in reversed(self.children):
            if child.poll() is None: child.send_signal(signal.SIGINT)
        for child in self.children:
            try: await asyncio.to_thread(child.wait, 4)
            except subprocess.TimeoutExpired: child.kill(); await asyncio.to_thread(child.wait)
        for task in self.tasks: task.cancel()
        for task in self.tasks:
            with suppress(asyncio.CancelledError): await task
        for log in self.logs: log.close()
        for fd in (self.master, self.slave):
            with suppress(OSError): os.close(fd)


class Remote:
    def __init__(self, client, base):
        self.client, self.base = client, base; self.seq = 0; self.state = {}; self.lease = None; self.session = None
        self.ws = self.task = None

    async def connect(self):
        self.ws = await self.client.ws_connect(self.base+'/ws', headers={'Origin': self.base})
        async def reader():
            async for msg in self.ws:
                if msg.type != aiohttp.WSMsgType.TEXT: continue
                data = json.loads(msg.data)
                if data['type'] == 'hello': self.session = data['session']
                elif data['type'] == 'state': self.state = data
                elif data['type'] == 'acquired': self.lease = data['lease']
        self.task = asyncio.create_task(reader())
        await until(lambda: self.state.get('ready') and self.session)

    async def send(self, kind, **kw):
        self.seq += 1
        await self.ws.send_json({'type': kind, 'session': self.session, 'seq': self.seq,
            'challenge': self.state.get('challenge'), **kw})

    async def acquire(self):
        self.lease = None
        await self.send('acquire'); await until(lambda: self.lease is not None)

    async def drive(self, duration=.4, linear=.1, angular=.2):
        deadline = time.monotonic()+duration
        while time.monotonic() < deadline:
            await self.send('velocity', lease=self.lease, linear=linear, angular=angular)
            await asyncio.sleep(.05)

    async def close(self):
        if self.ws: await self.ws.close()
        if self.task: await self.task


async def until(check, timeout=8):
    deadline = time.monotonic()+timeout
    while time.monotonic() < deadline:
        if check(): return
        await asyncio.sleep(.025)
    raise AssertionError('Timed out waiting for condition')


async def run(args):
    workspace = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix='leap-teleop-test-') as tmp:
        rig = Rig(tmp, args.port); checks = {}
        try:
            await rig.start()
            base = 'http://127.0.0.1:'+str(args.port)
            async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as client:
                for _ in range(100):
                    try:
                        async with client.get(base+'/api/state') as response:
                            if response.status == 200: break
                    except aiohttp.ClientError: pass
                    await asyncio.sleep(.1)
                else: raise AssertionError('Web service did not start')
                async def get_ready():
                    async with client.get(base+'/api/state') as response: return (await response.json())['ready']
                for _ in range(100):
                    if await get_ready(): break
                    await asyncio.sleep(.1)
                else: raise AssertionError('Serial telemetry not ready')
                if args.serve:
                    print('SIMULATOR_READY '+base, flush=True)
                    while True: await asyncio.sleep(1)
                remote = Remote(client, base); await remote.connect(); await remote.acquire()
                await remote.drive()
                assert any(abs(v-.1)<1e-5 and abs(w-.2)<1e-5 for _,v,w in rig.frames)
                checks['web_to_ros_to_mavlink_nonzero'] = True
                for linear, angular in ((.15, 0.), (-.15, 0.), (0., .6), (0., -.6)):
                    begin = time.monotonic()
                    await remote.drive(.15, linear=linear, angular=angular)
                    assert any(t >= begin and abs(v-linear)<1e-5 and abs(w-angular)<1e-5
                               for t,v,w in rig.frames)
                checks['both_axes_full_scale_both_directions_reach_serial'] = True
                last = time.monotonic(); await remote.close(); await asyncio.sleep(.25)
                assert rig.frames[-1][1:] == (0., 0.)
                checks['websocket_close_stops'] = True
                remote = Remote(client, base); await remote.connect(); await remote.acquire()
                await remote.drive(.2)
                last = time.monotonic(); await asyncio.sleep(.4)
                assert rig.frames[-1][1:] == (0., 0.) and not remote.state.get('active')
                checks['missing_browser_commands_stops'] = True
                await remote.acquire(); await remote.drive(.2)
                rig.telemetry_enabled = False
                await remote.drive(.8)
                assert rig.frames[-1][1:] == (0., 0.) and not remote.state.get('active')
                checks['stale_telemetry_stops'] = True
                rig.telemetry_enabled = True
                await until(lambda: remote.state.get('ready'))
                await remote.acquire(); await remote.drive(.2)
                rig.rotate(); after_rotate = time.monotonic()
                await asyncio.sleep(1.5)
                assert remote.state.get('ready') and not remote.state.get('active')
                assert all(v==0 and w==0 for t,v,w in rig.frames if t>after_rotate)
                checks['serial_reconnect_clears_motion'] = True
                await remote.acquire(); await remote.drive(.2)
                rig.web.kill(); await asyncio.to_thread(rig.web.wait)
                await asyncio.sleep(.65)
                assert rig.frames[-1][1:] == (0., 0.)
                checks['web_process_kill_serial_watchdog'] = True
                await remote.close()
                # Verify restart is stopped with the same config and simulated device.
                rig.web = rig.spawn('web', rig.web_args)
                await asyncio.sleep(1.)
                assert all(v==0 and w==0 for t,v,w in rig.frames if t>time.monotonic()-.4)
                checks['restart_does_not_resume'] = True
            report = {'passed': all(checks.values()), 'checks': checks, 'valid_tx_frames': len(rig.frames)}
            (workspace/'evidence/teleop-pty.json').write_text(json.dumps(report, indent=2)+'\n')
            print(json.dumps(report, indent=2))
        finally:
            await rig.close()
            for name in ('web', 'serial'):
                path = Path(tmp)/(name+'.log')
                if path.exists():
                    (workspace/'evidence'/('teleop-'+name+'.log')).write_text(path.read_text())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--serve', action='store_true'); parser.add_argument('--port', type=int, default=18876)
    args = parser.parse_args()
    asyncio.run(run(args))
