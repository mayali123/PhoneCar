#!/usr/bin/env python3
"""Long-press and browser-gesture QA on the isolated PTY rig, never the car."""
import asyncio
import json
from pathlib import Path
from playwright.async_api import async_playwright
from test_web_browser import wait_js


async def main():
    checks={};events=[];errors=[];warnings=[]
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
        context=await browser.new_context(viewport={'width':844,'height':390},is_mobile=True,has_touch=True,device_scale_factor=3)
        page=await context.new_page()
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('console',lambda m:warnings.append(m.text) if 'Unable to preventDefault' in m.text else None)
        await page.goto('http://127.0.0.1:18877')
        await wait_js(page,"Boolean(lease)")
        await page.evaluate("""() => {
            window.touchLog=[];window.cancelCount=0;
            for(const type of ['touchstart','touchmove'])document.addEventListener(type,e=>{
                if(e.target.closest('.pad')) touchLog.push({type,cancelable:e.cancelable,prevented:e.defaultPrevented});
            },{passive:true});
            document.addEventListener('pointercancel',()=>cancelCount++);
        }""")
        cdp=await context.new_cdp_session(page)
        for width,height in [(844,390),(390,844)]:
            await page.set_viewport_size({'width':width,'height':height})
            await wait_js(page,"Boolean(lease)")
            # Real touch taps: preventing default on the pads must not swallow button clicks.
            await wait_js(page,'Boolean(lease)')
            rect=await page.locator('#linear-pad').bounding_box()
            finger={'id':1,'x':rect['x']+rect['width']/2,'y':rect['y']+rect['height']/2}
            await cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[finger]})
            # Beyond normal browser long-press thresholds, before beginning the drag.
            await page.wait_for_timeout(1400)
            assert await page.evaluate('Boolean(lease) && pointers.linear !== null && values.linear===0')
            if height>width:finger['x']+=32
            else:finger['y']-=32
            await cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[finger]})
            await wait_js(page,"Number(document.querySelector('#linear-value').textContent)===.15")
            await page.wait_for_timeout(1200)
            assert await page.evaluate('Boolean(lease) && values.linear===1 && cancelCount===0')
            # Native UI cannot run headlessly; check cancelable browser defaults explicitly too.
            prevented=await page.evaluate("""() => {
              const result={};
              for(const type of ['contextmenu','selectstart','dragstart','gesturestart','gesturechange','gestureend']) {
                const e=new Event(type,{bubbles:true,cancelable:true});
                document.querySelector('#linear-thumb').dispatchEvent(e);result[type]=e.defaultPrevented;
              }
              return result;
            }""")
            assert all(prevented.values())
            checks['long_press_then_drag_'+str(width)+'x'+str(height)]=True
            checks['browser_defaults_canceled']=True
            assert await page.evaluate('values.linear===1')
            await cdp.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
            await wait_js(page,"Number(document.querySelector('#linear-value').textContent)===0")
            await page.locator('#stop').tap();await wait_js(page,'!lease')
        # Two fingers: suppress pinch/scroll defaults while both independent axes still work.
        await page.set_viewport_size({'width':844,'height':390})
        await wait_js(page,"Boolean(lease)")
        await wait_js(page,'Boolean(lease)')
        points=[]
        for i,axis in enumerate(['linear','angular']):
            r=await page.locator('#'+axis+'-pad').bounding_box()
            points.append({'id':i+1,'x':r['x']+r['width']/2,'y':r['y']+r['height']/2})
        await cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':points})
        await page.wait_for_timeout(1400)
        points[0]['y']-=32;points[1]['x']-=32
        await cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':points})
        await wait_js(page,"Number(document.querySelector('#linear-value').textContent)===.15 && Number(document.querySelector('#angular-value').textContent)===.6")
        assert await page.evaluate('cancelCount===0 && scrollX===0 && scrollY===0 && visualViewport.scale===1')
        checks['two_finger_long_press_drag_no_scroll_or_zoom']=True
        events=await page.evaluate('touchLog')
        assert any(e['type']=='touchstart' and e['prevented'] for e in events)
        assert any(e['type']=='touchmove' and e['prevented'] for e in events)
        assert all(e['prevented'] for e in events if e['cancelable'])
        checks['real_touch_defaults_prevented_nonpassive']=True
        # Genuine cancellation must still zero the command rather than keep driving.
        await cdp.send('Input.dispatchTouchEvent',{'type':'touchCancel','touchPoints':[]})
        await wait_js(page,"Number(document.querySelector('#linear-value').textContent)===0 && Number(document.querySelector('#angular-value').textContent)===0")
        checks['genuine_touch_cancel_stops']=True
        await page.locator('#stop').tap();await wait_js(page,'!lease')
        checks['auto_connect_and_stop_touch_tap_work']=True
        await browser.close()
    report={'passed':all(checks.values()) and not errors and not warnings,'checks':checks,'touch_events':events,'page_errors':errors,'passive_listener_warnings':warnings,'limitation':'Desktop Chromium touch emulation cannot reproduce Flyme system haptics or OS gestures.'}
    output=Path(__file__).resolve().parents[1]/'evidence'/'web-touch-gestures.json'
    output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2));assert report['passed']

if __name__=='__main__':asyncio.run(main())
