#!/usr/bin/env python3
"""Automatic control recovery on real ROS nodes and a fake MCU. No physical port."""
import asyncio
import json
from pathlib import Path
import tempfile
import time

from playwright.async_api import async_playwright
from test_teleop_pty import Rig, until
from test_web_browser import wait_js


async def main():
    root=Path(__file__).resolve().parents[1];checks={};errors=[]
    with tempfile.TemporaryDirectory(prefix='leap-auto-test-') as tmp:
        rig=Rig(tmp,18879);rig.telemetry_enabled=False
        try:
            await rig.start()
            async with async_playwright() as p:
                browser=await p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
                context=await browser.new_context(viewport={'width':844,'height':390},is_mobile=True,has_touch=True)
                page=await context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
                base='http://127.0.0.1:18879'
                # Wait for startup without opening the browser before the HTTP socket exists.
                import aiohttp
                async with aiohttp.ClientSession() as client:
                    for _ in range(100):
                        try:
                            async with client.get(base+'/api/state') as response:
                                if response.status==200:break
                        except aiohttp.ClientError:pass
                        await asyncio.sleep(.1)
                    else:raise AssertionError('Web node did not start')
                await page.goto(base)
                await wait_js(page,'ws && ws.readyState===WebSocket.OPEN')
                assert await page.locator('#enable').count()==0
                assert not await page.evaluate('Boolean(lease)')
                checks['no_start_button_and_waits_for_car']=True
                rig.telemetry_enabled=True
                await wait_js(page,'Boolean(lease)',timeout=10000)
                assert await page.evaluate('values.linear===0 && values.angular===0')
                checks['open_page_acquires_without_click']=True
                cdp=await context.new_cdp_session(page)
                async def touch_drive():
                    await wait_js(page,'Boolean(lease)')
                    r=await page.locator('#linear-pad').bounding_box()
                    finger={'id':1,'x':r['x']+r['width']/2,'y':r['y']+r['height']/2}
                    await cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[finger]})
                    finger['y']-=32
                    await cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[finger]})
                    await wait_js(page,'values.linear===1')
                    await until(lambda: rig.frames and abs(rig.frames[-1][1]-.15)<1e-5)
                    return finger
                async def release_touch():
                    await cdp.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
                async def zero_stays():
                    await wait_js(page,'Boolean(lease) && values.linear===0 && values.angular===0')
                    begin=time.monotonic();await asyncio.sleep(.55)
                    recent=[v for t,v,w in rig.frames if t>begin]
                    assert len(recent)>3 and all(v==0 for v in recent)
                # Disconnect while the finger is still held. Recovery may not replay the held speed.
                finger=await touch_drive();old_session=await page.evaluate('session')
                await context.set_offline(True)
                await wait_js(page,'!lease',timeout=3000)
                await asyncio.sleep(.6);assert rig.frames[-1][1:]==(0.,0.)
                await context.set_offline(False)
                await wait_js(page,f'Boolean(lease) && session!=={json.dumps(old_session)}',timeout=12000)
                await zero_stays()
                finger['y']-=5
                await cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[finger]})
                assert await page.evaluate('values.linear===0')
                await release_touch()
                checks['network_reconnect_auto_zero_no_held_finger_replay']=True
                # An ordinary server-side socket close also retries automatically.
                old_lease=await page.evaluate('lease');await page.evaluate('ws.close()')
                await wait_js(page,f'Boolean(lease) && lease!=={json.dumps(old_lease)}',timeout=10000)
                await zero_stays();checks['socket_close_retries']=True
                # Serial telemetry loss/recovery and USB reconnection.
                await touch_drive();old_lease=await page.evaluate('lease')
                rig.telemetry_enabled=False
                await wait_js(page,'!ready && !lease',timeout=4000)
                assert rig.frames[-1][1:]==(0.,0.)
                rig.telemetry_enabled=True
                await wait_js(page,f'Boolean(lease) && lease!=={json.dumps(old_lease)}',timeout=6000)
                await zero_stays();await release_touch()
                checks['telemetry_returns_auto_zero']=True
                old_lease=await page.evaluate('lease');rig.rotate()
                await wait_js(page,f'Boolean(lease) && lease!=={json.dumps(old_lease)}',timeout=7000)
                await zero_stays();checks['usb_reconnect_auto_zero']=True
                # Restart the actual web node; serial watchdog must stop independently.
                await touch_drive();old_session=await page.evaluate('session')
                rig.web.kill();await asyncio.to_thread(rig.web.wait)
                await asyncio.sleep(.7);assert rig.frames[-1][1:]==(0.,0.)
                await asyncio.sleep(1.) # Exercise retries while no server is listening.
                rig.web=rig.spawn('web',rig.web_args)
                await wait_js(page,f'Boolean(lease) && session!=={json.dumps(old_session)}',timeout=12000)
                await zero_stays();await release_touch()
                checks['web_service_restart_auto_recovers']=True
                # Stop clears the held touch; connection re-arms at zero without an enable button.
                finger=await touch_drive();old_lease=await page.evaluate('lease')
                await page.locator('#stop').click()
                await wait_js(page,f'Boolean(lease) && lease!=={json.dumps(old_lease)}',timeout=5000)
                await zero_stays()
                finger['y']-=5;await cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[finger]})
                assert await page.evaluate('values.linear===0')
                await release_touch();checks['stop_auto_rearms_zero_requires_new_touch']=True
                # Blur must not re-acquire in the background; focus restores at zero.
                await touch_drive()
                await page.evaluate("window.dispatchEvent(new Event('blur'))")
                await wait_js(page,'!lease');await page.wait_for_timeout(800)
                assert not await page.evaluate('Boolean(lease)') and rig.frames[-1][1:]==(0.,0.)
                await page.evaluate("window.dispatchEvent(new Event('focus'))")
                await zero_stays();await release_touch()
                checks['focus_return_auto_zero_no_background_control']=True
                # Embedded browsers may suspend/restore a page through their back-forward cache.
                old_session=await page.evaluate('session')
                await page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}))")
                await wait_js(page,'!lease')
                await page.wait_for_timeout(800)
                assert not await page.evaluate('Boolean(lease)')
                await page.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))")
                await wait_js(page,f'Boolean(lease) && session!=={json.dumps(old_session)}',timeout=6000)
                await zero_stays()
                checks['cached_page_return_auto_reconnects']=True
                # A silent downstream stall expires locally; restoring states auto-recovers.
                await touch_drive();old_lease=await page.evaluate('lease')
                await page.evaluate("""() => { window.savedReceive=ws.onmessage;ws.onmessage=e=>{if(JSON.parse(e.data).type!=='state')savedReceive(e);}; }""")
                await wait_js(page,'!lease',timeout=3000)
                await page.evaluate('() => { ws.onmessage=window.savedReceive; }')
                await wait_js(page,f'Boolean(lease) && lease!=={json.dumps(old_lease)}',timeout=6000)
                await zero_stays();await release_touch()
                checks['stale_state_recovery_auto_zero']=True
                # Viewer cannot steal control and auto-takes over only once the owner leaves.
                viewer_context=await browser.new_context(viewport={'width':844,'height':390},is_mobile=True,has_touch=True)
                viewer=await viewer_context.new_page();await viewer.goto(base)
                await wait_js(viewer,"document.querySelector('#control-status').textContent==='仅查看'")
                assert not await viewer.evaluate('Boolean(lease)') and await page.evaluate('Boolean(lease)')
                await viewer.evaluate("window.dispatchEvent(new Event('blur'));window.dispatchEvent(new Event('focus'))")
                await page.wait_for_timeout(300);assert await page.evaluate('Boolean(lease)')
                checks['viewer_does_not_steal_or_interrupt_owner']=True
                await page.close()
                await wait_js(viewer,'Boolean(lease)',timeout=6000)
                assert await viewer.evaluate('values.linear===0 && values.angular===0')
                checks['viewer_automatically_takes_released_control']=True
                await viewer_context.close();await browser.close()
            await asyncio.sleep(.4);assert rig.frames[-1][1:]==(0.,0.)
            report={'passed':all(checks.values()) and not errors,'checks':checks,'page_errors':errors,'valid_serial_frames':len(rig.frames)}
            (root/'evidence/web-auto-connect.json').write_text(json.dumps(report,indent=2)+'\n')
            print(json.dumps(report,indent=2));assert report['passed']
        finally:
            await rig.close()
            for name in ('web','serial'):
                path=Path(tmp)/(name+'.log')
                if path.exists():(root/'evidence'/('auto-'+name+'.log')).write_text(path.read_text())

if __name__=='__main__':asyncio.run(main())
