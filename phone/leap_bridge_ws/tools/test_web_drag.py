#!/usr/bin/env python3
"""Exercise real center-to-endpoint drags and long holds, only on the PTY rig."""
import asyncio
import json
from pathlib import Path
from playwright.async_api import async_playwright
from test_web_browser import wait_js


async def main():
    checks = {}; measurements = []; errors = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
        context = await browser.new_context(viewport={'width':844,'height':390},is_mobile=True,has_touch=True,device_scale_factor=3)
        page = await context.new_page()
        page.on('pageerror',lambda e: errors.append(str(e)))
        await page.goto('http://127.0.0.1:18877')
        await wait_js(page,"Boolean(lease)")
        cdp=await context.new_cdp_session(page)
        for width,height in [(844,390),(667,375),(568,320),(390,844),(375,667),(320,568)]:
            await page.set_viewport_size({'width':width,'height':height})
            await wait_js(page,"Boolean(lease)")
            rotated=height>width
            for axis in ['linear','angular']:
                box=await page.locator('#'+axis+'-pad').bounding_box()
                distance=await page.locator('#'+axis+'-pad').evaluate('e=>inputTravel(e,e.id==="linear-pad")*.91')
                assert distance<=35, (width,height,distance)
                def contact(offset):
                    x,y=(0,-offset) if axis=='linear' else (-offset,0)
                    if rotated:x,y=-y,x
                    return {'id':1,'x':box['x']+box['width']/2+x,'y':box['y']+box['height']/2+y}
                for sign in [1,-1]:
                    # Start 7 px off-center, as a thumb naturally lands, then drag.
                    finger=contact(7)
                    await cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[finger]})
                    await page.wait_for_timeout(110)
                    assert await page.evaluate('values.'+axis+'===0'), 'grab caused an initial jump'
                    finger=contact(7+sign*distance)
                    await cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[finger]})
                    await wait_js(page,f"values.{axis} === {sign} && Math.abs(Number(document.querySelector('#{axis}-value').textContent)-({sign}*limits.{axis})) < .001")
                    await cdp.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
                    await wait_js(page,f"Number(document.querySelector('#{axis}-value').textContent)===0")
                measurements.append({'viewport':[width,height],'axis':axis,'full_scale_drag_px':round(distance,2),'both_directions_full_scale':True})
            await page.locator('#stop').click()
            await wait_js(page,'!lease')
        checks['center_drag_both_axes_both_signs_six_viewports']=True
        checks['off_center_grab_no_jump']=True
        checks['full_scale_within_35_css_pixels']=True
        await page.set_viewport_size({'width':844,'height':390})
        await wait_js(page,"Boolean(lease)")
        await wait_js(page,'Boolean(lease)')
        linear=await page.locator('#linear-pad').bounding_box()
        finger={'id':1,'x':linear['x']+linear['width']/2,'y':linear['y']+linear['height']/2}
        await cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[finger]})
        finger['y']-=32
        await cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[finger]})
        await wait_js(page,"values.linear===1 && Number(document.querySelector('#linear-value').textContent)===.15")
        # A queued state from before acquire must not reset the newer lease.
        await page.evaluate("applyState({...JSON.parse(JSON.stringify({ready:true,connected:true,limits,target:{linear:0,angular:0},reason:'尚未启用控制',active:false,mine:false})),ack_seq:-1})")
        assert await page.evaluate('Boolean(lease) && values.linear===1')
        checks['pre_acquire_state_does_not_revoke_new_lease']=True
        # Finger leaves the circle; pointer capture must preserve the held axis.
        finger['y']-=100
        await cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[finger]})
        assert await page.evaluate('Boolean(lease) && values.linear===1')
        checks['drag_outside_disc_keeps_capture']=True
        # Record every browser state, not just a sample at the end of the hold.
        await page.evaluate("""() => {
          window.holdStates=[]; window.holdErrors=[]; const receive=ws.onmessage;
          ws.onmessage=e=>{const d=JSON.parse(e.data); if(d.type==='state')holdStates.push({active:d.active,target:d.target.linear}); if(d.type==='error')holdErrors.push(d);receive(e);};
        }""")
        for _ in range(30):
            await page.wait_for_timeout(1000)
            assert await page.evaluate('Boolean(lease) && values.linear===1')
        states=await page.evaluate('({states:holdStates,errors:holdErrors})')
        assert len(states['states'])>200 and not states['errors']
        assert all(s['active'] and abs(s['target']-.15)<.0001 for s in states['states'])
        checks['continuous_30_second_hold_no_recenter_or_drop']=True
        await cdp.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
        await wait_js(page,"Number(document.querySelector('#linear-value').textContent)===0")
        await page.locator('#stop').click()
        await page.screenshot(path='leap_bridge_ws/evidence/web-optimized-landscape.png')
        await browser.close()
    report={'passed':all(checks.values()) and not errors,'checks':checks,'measurements':measurements,'hold_state_count':len(states['states']),'page_errors':errors}
    out=Path(__file__).resolve().parents[1]/'evidence'/'web-drag-endurance.json'
    out.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2));assert report['passed']

if __name__=='__main__':asyncio.run(main())
