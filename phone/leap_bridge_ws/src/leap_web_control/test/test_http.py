import asyncio
import pytest
from aiohttp import ClientSession, CookieJar, WSServerHandshakeError
from aiohttp.test_utils import TestServer
from leap_web_control.server import Gateway


@pytest.mark.asyncio
async def test_passwordless_origin_ownership_stale_and_disconnect():
    outputs = []
    g = Gateway(lambda *v: outputs.append(v),
                lambda: {'ready': True, 'connected': True, 'generation': 'boot', 'actual': None, 'battery': None})
    async with TestServer(g.app()) as server:
        origin = str(server.make_url('')).rstrip('/')
        headers = {'Origin': origin}
        async with ClientSession(cookie_jar=CookieJar(unsafe=True)) as client:
            assert (await client.get(server.make_url('/'))).status == 200
            assert (await client.get(server.make_url('/api/state'))).status == 200
            with pytest.raises(WSServerHandshakeError):
                await client.ws_connect(server.make_url('/ws'), headers={'Origin': 'http://evil.example'})
            ws = await client.ws_connect(server.make_url('/ws'), headers=headers)
            session = (await ws.receive_json())['session']
            state = await ws.receive_json()
            def msg(kind, seq, **kw):
                return {'session': session, 'seq': seq, 'type': kind, 'challenge': state['challenge'], **kw}
            await ws.send_json(msg('acquire', 1))
            while True:
                data = await ws.receive_json()
                if data['type'] == 'acquired': break
                state = data
            lease = data['lease']
            await ws.send_json(msg('velocity', 2, lease=lease, linear=.1, angular=.2))
            await asyncio.sleep(.03)
            assert outputs[-1] == (.1, .2)
            # Replayed sequence must revoke control and stop.
            await ws.send_json(msg('velocity', 2, lease=lease, linear=.1, angular=.2))
            await asyncio.sleep(.03)
            assert g.control.owner is None and outputs[-1] == (0., 0.)
            await ws.close()
            ws = await client.ws_connect(server.make_url('/ws'), headers=headers)
            session = (await ws.receive_json())['session']
            state = await ws.receive_json()
            await asyncio.sleep(g.challenge_timeout + .03)
            await ws.send_json(msg('acquire', 1))
            await asyncio.sleep(.03)
            assert g.control.owner is None
            await ws.close()
            # Fresh connection: acquired control is released immediately on close.
            ws = await client.ws_connect(server.make_url('/ws'), headers=headers)
            session = (await ws.receive_json())['session']; state = await ws.receive_json()
            await ws.send_json(msg('acquire', 1))
            while (data := await ws.receive_json())['type'] != 'acquired': state = data
            await ws.send_json(msg('velocity', 2, lease=data['lease'], linear=.1, angular=.2))
            await asyncio.sleep(.02)
            await ws.close(); await asyncio.sleep(.03)
            assert g.control.owner is None and outputs[-1] == (0., 0.)


@pytest.mark.asyncio
async def test_round_trip_jitter_does_not_extend_command_watchdog():
    outputs = []
    gateway = Gateway(lambda *v: outputs.append(v),
                      lambda: {'ready': True, 'connected': True, 'generation': 'boot'})
    async with TestServer(gateway.app()) as server:
        origin = str(server.make_url('')).rstrip('/')
        async with ClientSession() as client:
            async with client.ws_connect(server.make_url('/ws'), headers={'Origin': origin}) as ws:
                session = (await ws.receive_json())['session']
                state = await ws.receive_json()
                # Old implementation rejected this despite a working command stream.
                await asyncio.sleep(.34)
                await ws.send_json({'type': 'acquire', 'session': session, 'seq': 1,
                                    'challenge': state['challenge']})
                while (data := await ws.receive_json())['type'] != 'acquired':
                    assert data['type'] != 'error'
                await ws.send_json({'type': 'velocity', 'session': session, 'seq': 2,
                                    'challenge': state['challenge'], 'lease': data['lease'],
                                    'linear': .1, 'angular': 0.})
                await asyncio.sleep(.03)
                assert outputs[-1] == (.1, 0.)
                # No new operations still stops at 300 ms, independent of nonce TTL.
                await asyncio.sleep(.34)
                assert gateway.control.owner is None and outputs[-1] == (0., 0.)


@pytest.mark.asyncio
async def test_scoped_release_cannot_interrupt_another_connection():
    outputs=[]
    gateway=Gateway(lambda *v:outputs.append(v),lambda:{'ready':True,'connected':True,'generation':'boot'})
    async with TestServer(gateway.app()) as server:
        origin=str(server.make_url('')).rstrip('/')
        async with ClientSession() as client:
            owner=await client.ws_connect(server.make_url('/ws'),headers={'Origin':origin})
            session=(await owner.receive_json())['session'];state=await owner.receive_json()
            await owner.send_json({'type':'acquire','session':session,'seq':1,'challenge':state['challenge']})
            while (data:=await owner.receive_json())['type']!='acquired': pass
            assert data['generation']=='boot'
            lease=data['lease']
            await owner.send_json({'type':'velocity','session':session,'seq':2,'challenge':state['challenge'],'lease':lease,'linear':.1,'angular':0.})
            await asyncio.sleep(.02)
            viewer=await client.ws_connect(server.make_url('/ws'),headers={'Origin':origin})
            view_session=(await viewer.receive_json())['session']
            await viewer.send_json({'type':'release','session':view_session,'seq':1})
            await asyncio.sleep(.02)
            assert gateway.control.owner==session and outputs[-1]==(.1,0.)
            await owner.send_json({'type':'release','session':session,'seq':3})
            await asyncio.sleep(.02)
            assert gateway.control.owner is None and outputs[-1]==(0.,0.)
            await viewer.close();await owner.close()
