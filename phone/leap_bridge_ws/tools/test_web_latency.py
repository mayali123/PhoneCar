#!/usr/bin/env python3
"""Bounded-latency proxy and browser tests; upstream MUST be the isolated PTY rig."""
import argparse
import asyncio
from contextlib import suppress
import json
from pathlib import Path
import time

from test_web_browser import wait_js

import aiohttp
from aiohttp import web
from playwright.async_api import async_playwright

UPSTREAM = 'http://127.0.0.1:18877'


class DelayProxy:
    def __init__(self, delay=.18, jitter=0.):
        self.delay, self.jitter = delay, jitter
        self.relay_tasks = set()

    async def relay(self, source, target):
        queue = asyncio.Queue(maxsize=100)
        async def read():
            previous = 0.; count = 0
            async for message in source:
                if message.type != aiohttp.WSMsgType.TEXT: break
                count += 1
                due = max(previous, time.monotonic()+self.delay+(self.jitter if count % 17 == 0 else 0.))
                previous = due
                await queue.put((due, message.data))
            await queue.put(None)
        reader = asyncio.create_task(read())
        try:
            while True:
                item = await queue.get()
                if item is None: break
                due, data = item
                await asyncio.sleep(max(0., due-time.monotonic()))
                await target.send_str(data)
        finally:
            reader.cancel()
            with suppress(asyncio.CancelledError): await reader

    async def handle(self, request):
        async with aiohttp.ClientSession() as client:
            if request.path == '/ws':
                downstream = web.WebSocketResponse(heartbeat=5)
                await downstream.prepare(request)
                async with client.ws_connect(UPSTREAM+'/ws', origin=UPSTREAM) as upstream:
                    tasks = [asyncio.create_task(self.relay(downstream, upstream)),
                             asyncio.create_task(self.relay(upstream, downstream))]
                    try:
                        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    finally:
                        for task in tasks: task.cancel()
                        await asyncio.gather(*tasks, return_exceptions=True)
                return downstream
            async with client.get(UPSTREAM+request.path_qs) as response:
                data = await response.read()
                return web.Response(body=data, status=response.status, headers={
                    k:v for k,v in response.headers.items()
                    if k.lower() in ('content-type', 'content-security-policy', 'cache-control')})

    async def start(self, port=18878):
        app = web.Application(); app.router.add_get('/{path:.*}', self.handle)
        self.runner = web.AppRunner(app); await self.runner.setup()
        await web.TCPSite(self.runner, '127.0.0.1', port).start()
        return 'http://127.0.0.1:'+str(port)

    async def close(self):
        await self.runner.cleanup()


async def handshake(base):
    state = {}; session = lease = None; errors = []; samples = []
    async with aiohttp.ClientSession() as client:
        async with client.ws_connect(base+'/ws', origin=base) as ws:
            async def read():
                nonlocal session, lease, state
                async for message in ws:
                    if message.type != aiohttp.WSMsgType.TEXT: break
                    data = json.loads(message.data)
                    if data['type'] == 'hello': session = data['session']
                    elif data['type'] == 'acquired': lease = data['lease']
                    elif data['type'] == 'state': state = data; samples.append(data)
                    elif data['type'] == 'error': errors.append(data)
            reader = asyncio.create_task(read())
            seq = 0
            async def send(kind, **extra):
                nonlocal seq
                seq += 1
                await ws.send_json({'type':kind, 'session':session, 'seq':seq,
                                   'challenge':state.get('challenge'), **extra})
            try:
                deadline=time.monotonic()+4
                while not (session and state.get('ready')) and time.monotonic()<deadline: await asyncio.sleep(.01)
                await send('acquire')
                while lease is None and not errors and time.monotonic()<deadline: await asyncio.sleep(.01)
                if lease:
                    end=time.monotonic()+2
                    while time.monotonic()<end:
                        await send('velocity', lease=lease, linear=.1, angular=0.)
                        await asyncio.sleep(.05)
                await send('stop'); await asyncio.sleep(.6)
            finally:
                reader.cancel()
                with suppress(asyncio.CancelledError): await reader
    return {'errors': errors, 'moving_states':sum(s['target']['linear']>.09 for s in samples),
            'states': len(samples), 'final_active': samples[-1]['active'] if samples else None}


async def browser_hold(base, seconds=30):
    errors=[]
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
        context=await browser.new_context(viewport={'width':844,'height':390},is_mobile=True,has_touch=True)
        page=await context.new_page();page.on('pageerror',lambda e: errors.append(str(e)))
        await page.goto(base)
        await wait_js(page,"Boolean(lease)")
        await page.evaluate("""() => {
            window.observedStates=[];window.rejections=[];window.holding=false;
            const receive=ws.onmessage;
            ws.onmessage=event=>{const d=JSON.parse(event.data);
                if(d.type==='state' && holding)observedStates.push({active:d.active,target:d.target.linear});
                if(d.type==='error')rejections.push(d);receive(event);};
        }""")
        await wait_js(page,'Boolean(lease)')
        cdp=await context.new_cdp_session(page)
        pad=await page.locator('#linear-pad').bounding_box()
        finger={'id':1,'x':pad['x']+pad['width']/2,'y':pad['y']+pad['height']/2}
        await cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[finger]})
        finger['y']-=32
        await cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[finger]})
        await wait_js(page,"Boolean(lease) && Number(document.querySelector('#linear-value').textContent)===.15")
        await page.evaluate('holding=true')
        for _ in range(seconds):
            await page.wait_for_timeout(1000)
            assert await page.evaluate('Boolean(lease) && values.linear===1'), await page.locator('#reason').text_content()
        report=await page.evaluate('({states:observedStates,errors:rejections})')
        assert len(report['states'])>seconds*6 and not report['errors'] and not errors
        assert all(s['active'] and abs(s['target']-.15)<.0001 for s in report['states'])
        await page.evaluate('holding=false')
        await cdp.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
        await wait_js(page,"Number(document.querySelector('#linear-value').textContent)===0")
        assert await page.evaluate('Boolean(lease)')
        await page.locator('#stop').click();await wait_js(page,'!lease')
        await browser.close()
    return {'passed':True,'hold_seconds':seconds,'states':len(report['states']),'rejections':report['errors'],'page_errors':errors,'release_stops':True}


async def main():
    parser=argparse.ArgumentParser();parser.add_argument('--baseline',action='store_true');parser.add_argument('--browser',action='store_true');args=parser.parse_args()
    proxy=DelayProxy(jitter=.08 if args.browser else 0.);base=await proxy.start()
    try:
        report=await browser_hold(base) if args.browser else await handshake(base)
        report['round_trip_ms']=360
        report['one_way_jitter_ms']=80 if args.browser else 0
        name='latency-baseline.json' if args.baseline else 'latency-browser.json' if args.browser else 'latency-handshake.json'
        path=Path(__file__).resolve().parents[1]/'evidence'/name
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
        print(json.dumps(report,ensure_ascii=False,indent=2))
        if not (args.baseline or args.browser): assert not report['errors'] and report['moving_states']>10 and not report['final_active']
    finally:
        await proxy.close()

if __name__=='__main__': asyncio.run(main())
