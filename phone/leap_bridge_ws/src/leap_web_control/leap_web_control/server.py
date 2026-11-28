"""Bounded LAN-only, same-origin HTTP/WebSocket interface."""
import asyncio
from collections import Counter, deque
from contextlib import suppress
import ipaddress
import json
import math
from pathlib import Path
import secrets
import time

from aiohttp import web, WSMsgType
from .safety import ControlLease

STATIC = Path(__file__).with_name('static')
LAN_NETS = tuple(ipaddress.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '127.0.0.0/8'))


def local_address(value):
    try:
        ip = ipaddress.ip_address(value)
        return any(ip in net for net in LAN_NETS)
    except ValueError:
        return False


class Gateway:
    def __init__(self, publish, telemetry, max_linear=.15, max_angular=.6, timeout=.3):
        self.telemetry = telemetry
        self.control = ControlLease(publish, max_linear, max_angular, timeout)
        self.clients = {}
        # Round-trip nonce lifetime is separate from the 300 ms command watchdog.
        self.challenge_timeout = .75
        self.events = Counter()
        self.last_rejection = ''

    def health(self):
        return self.telemetry()

    @web.middleware
    async def guard(self, request, handler):
        # Accept LAN IP hosts and the phone's mDNS name; reject DNS rebinding.
        host = request.host.split(':', 1)[0]
        if not local_address(request.remote or '') or not (local_address(host) or host in ('localhost', 'xiaomi-6.local')):
            raise web.HTTPForbidden(text='LAN access only')
        if request.method == 'POST' or request.path == '/ws':
            if request.headers.get('Origin') != request.scheme+'://'+request.host:
                raise web.HTTPForbidden(text='Invalid origin')
        response = await handler(request)
        response.headers.update({'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
            'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY',
            'Content-Security-Policy': "default-src 'self'; connect-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'"})
        return response

    def state(self, client=None):
        return {'type': 'state', **self.health(), 'active': self.control.owner is not None,
                'mine': client is not None and self.control.owner == client,
                'reason': self.control.reason,
                'target': {'linear': self.control.velocity[0], 'angular': self.control.velocity[1]},
                'limits': {'linear': self.control.max_linear, 'angular': self.control.max_angular}}

    async def get_state(self, request):
        return web.json_response({**self.state(), 'link': {
            'clients': len(self.clients), 'events': dict(self.events),
            'last_rejection': self.last_rejection}})

    async def websocket(self, request):
        if len(self.clients) >= 8:
            raise web.HTTPServiceUnavailable(text='Too many pages')
        ws = web.WebSocketResponse(max_msg_size=2048, heartbeat=5)
        await ws.prepare(request)
        client = secrets.token_urlsafe(18)
        info = {'ws': ws, 'challenges': {}, 'sequence': -1,
                'arrivals': deque()}
        self.clients[client] = info
        self.events['connections'] += 1
        try:
            await ws.send_json({'type': 'hello', 'session': client})
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    break
                now = time.monotonic()
                arrivals = info['arrivals']
                while arrivals and now-arrivals[0] > 1.:
                    arrivals.popleft()
                arrivals.append(now)
                if len(arrivals) > 60:
                    break
                try:
                    data = json.loads(msg.data)
                    if not isinstance(data, dict) or data.get('session') != client:
                        raise ValueError('连接已过期')
                    seq = data.get('seq')
                    if type(seq) is not int or seq <= info['sequence'] or seq > 2**53:
                        raise ValueError('过期或乱序指令')
                    info['sequence'] = seq
                    kind = data.get('type')
                    # A stop is always accepted from a same-origin LAN connection.
                    if kind == 'stop':
                        self.control.release('已停止，等待新的操作')
                    elif kind == 'release':
                        # Lifecycle events release only this connection's control.
                        # A late close/blur from a viewer cannot interrupt a new owner.
                        if self.control.owner == client:
                            self.control.release('控制已释放，等待自动连接')
                    else:
                        issued = info['challenges'].get(str(data.get('challenge')), -math.inf)
                        if now-issued >= self.challenge_timeout:
                            raise ValueError('网络指令过期，等待自动连接')
                        health = self.health()
                        self.control.tick(now, health['ready'], health.get('generation'))
                        if kind == 'acquire':
                            lease = self.control.acquire(client, now, health['ready'], health.get('generation'))
                            await ws.send_json({'type': 'acquired', 'lease': lease, 'ack_seq': seq,
                                                'generation': health.get('generation')})
                        elif kind == 'velocity':
                            self.control.command(client, data.get('lease'), data.get('linear'), data.get('angular'), now)
                            self.events['commands'] += 1
                        else:
                            raise ValueError('未知指令')
                except (ValueError, TypeError, KeyError) as error:
                    self.events['rejected'] += 1
                    self.last_rejection = str(error)
                    if self.control.owner == client:
                        self.control.release('指令无效或过期，已停止')
                    await ws.send_json({'type': 'error', 'message': str(error) if isinstance(error, ValueError)
                                        else '指令格式无效，已停止'})
        finally:
            if self.control.owner == client:
                self.control.release('网页断开，已停止')
            self.clients.pop(client, None)
            self.events['closed'] += 1
            await ws.close()
        return ws

    async def ticker(self):
        counter = 0
        while True:
            now = time.monotonic()
            health = self.health()
            self.control.tick(now, health['ready'], health.get('generation'))
            if counter % 2 == 0:
                for client, info in list(self.clients.items()):
                    info['challenges'] = {k: v for k, v in info['challenges'].items() if now-v < self.challenge_timeout}
                    nonce = secrets.token_urlsafe(12)
                    info['challenges'][nonce] = now
                    message = {**self.state(client), 'challenge': nonce, 'ack_seq': info['sequence'], 'server_time': now}
                    # Never let a slow receiver block the watchdog for other clients.
                    if info.get('sending') and not info['sending'].done():
                        continue
                    info['sending'] = asyncio.create_task(self.send_state(info['ws'], message))
            counter += 1
            await asyncio.sleep(.05)

    @staticmethod
    async def send_state(ws, message):
        try:
            await asyncio.wait_for(ws.send_json(message), timeout=.15)
        except (asyncio.TimeoutError, ConnectionError, RuntimeError):
            await ws.close()

    async def lifecycle(self, app):
        task = asyncio.create_task(self.ticker())
        self.control.release('等待自动连接')
        yield
        self.control.release('服务停止')
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    async def shutdown(self, app):
        self.control.release('服务停止')
        await asyncio.gather(*(i['ws'].close(code=1001) for i in list(self.clients.values())), return_exceptions=True)

    def app(self):
        app = web.Application(client_max_size=4096, middlewares=[self.guard])
        app.router.add_get('/api/state', self.get_state)
        app.router.add_get('/ws', self.websocket)
        async def asset(request):
            name = request.match_info.get('name') or 'index.html'
            if name not in ('index.html', 'app.js', 'style.css'):
                raise web.HTTPNotFound()
            return web.FileResponse(STATIC/name)
        app.router.add_get('/', asset)
        app.router.add_get('/{name}', asset)
        app.cleanup_ctx.append(self.lifecycle)
        app.on_shutdown.append(self.shutdown)
        return app
