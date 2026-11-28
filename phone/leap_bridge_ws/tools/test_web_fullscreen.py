#!/usr/bin/env python3
"""Fullscreen lifecycle regression tests against the isolated PTY rig."""
import asyncio
import json
from pathlib import Path
from playwright.async_api import async_playwright
from test_web_browser import wait_js


async def main():
    checks={};errors=[]
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
        context=await browser.new_context(viewport={'width':844,'height':390},is_mobile=True,has_touch=True)
        page=await context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
        await page.goto('http://127.0.0.1:18877')
        await wait_js(page,"Boolean(lease)")
        identity=await page.evaluate('({session,lease})')
        await page.evaluate("""() => {
          window.fullscreenSocket=ws;window.fullscreenMessages=[];
          const send=ws.send.bind(ws);
          ws.send=raw=>{fullscreenMessages.push(JSON.parse(raw).type);send(raw);};
        }""")
        async def same_connection():
            await page.wait_for_timeout(150)
            current=await page.evaluate('({session,lease})')
            assert current==identity, (identity,current)
            assert await page.evaluate("ws===fullscreenSocket && document.querySelector('#control-status').textContent==='已连接'")
        # Hold a nonzero command in the fake rig, then enter fullscreen.
        await page.locator('#linear-pad').focus();await page.keyboard.down('ArrowUp')
        await wait_js(page,"Number(document.querySelector('#linear-value').textContent)===.15")
        # Real native Fullscreen API; only the OS/browser back action is represented by exitFullscreen.
        await page.locator('#fullscreen').tap()
        await wait_js(page,"!!document.fullscreenElement && !fullscreenBusy")
        assert await page.locator('#fullscreen').get_attribute('aria-label')=='退出全屏'
        await same_connection()
        await wait_js(page,"Number(document.querySelector('#linear-value').textContent)===0")
        await page.keyboard.up('ArrowUp')
        checks['fullscreen_zeros_motion_without_releasing_control']=True
        await page.evaluate('document.exitFullscreen()')
        await wait_js(page,"!document.fullscreenElement && document.querySelector('#fullscreen').getAttribute('aria-pressed')==='false'")
        await page.locator('#fullscreen').tap();await wait_js(page,'!!document.fullscreenElement && !fullscreenBusy')
        await page.locator('#fullscreen').tap();await wait_js(page,'!document.fullscreenElement && !fullscreenBusy')
        checks['enter_browser_exit_reenter_button_exit']=True
        for _ in range(4):
            await page.locator('#fullscreen').tap();await wait_js(page,'!!document.fullscreenElement && !fullscreenBusy')
            await page.locator('#fullscreen').tap();await wait_js(page,'!document.fullscreenElement && !fullscreenBusy')
        await same_connection()
        checks['repeated_toggle_no_stuck_state']=True
        await page.evaluate("history.pushState({}, '', '#controller')")
        before=page.url
        await page.locator('#fullscreen').tap();await wait_js(page,'!!document.fullscreenElement && !fullscreenBusy')
        await page.locator('#logout').tap();await wait_js(page,'!document.fullscreenElement && !fullscreenBusy')
        assert page.url==before
        await same_connection()
        checks['page_back_exits_fullscreen_before_history']=True
        await wait_js(page,'!!lease')
        await page.locator('#fullscreen').tap();await wait_js(page,'!!document.fullscreenElement && !fullscreenBusy')
        await same_connection()
        assert await page.evaluate('values.linear===0 && values.angular===0')
        checks['fullscreen_transition_preserves_session_and_lease']=True
        await page.locator('#fullscreen').tap();await wait_js(page,'!document.fullscreenElement && !fullscreenBusy')
        # A stuck direction-lock request previously kept the click flow pending.
        await page.evaluate("""() => {
          window.unlockCalls=0;
          screen.orientation.lock=()=>new Promise(resolve=>window.finishLock=resolve);
          screen.orientation.unlock=()=>{unlockCalls++;};
        }""")
        await page.locator('#fullscreen').tap();await wait_js(page,'!!document.fullscreenElement && !fullscreenBusy')
        await page.locator('#fullscreen').tap();await wait_js(page,'!document.fullscreenElement && !fullscreenBusy')
        await page.evaluate('finishLock()');await page.wait_for_timeout(50)
        assert await page.evaluate('unlockCalls>0 && !isFullscreen()')
        await same_connection()
        checks['pending_orientation_lock_does_not_block_exit']=True
        # Simulate a host returning a promise but never delivering fullscreen state.
        await page.evaluate("() => {document.documentElement.requestFullscreen=()=>new Promise(()=>{});}")
        await page.locator('#fullscreen').tap()
        await wait_js(page,'!fullscreenBusy && !document.querySelector("#fullscreen").disabled',timeout=3500)
        assert not await page.evaluate('isFullscreen()')
        await same_connection()
        checks['unresponsive_host_recovers_button']=True
        # Older embedded engines expose prefixed methods/events instead of standard ones.
        await page.evaluate("""() => {
          document.documentElement.requestFullscreen=undefined;document.exitFullscreen=undefined;
          window.prefixedFull=null;
          Object.defineProperty(document,'webkitFullscreenElement',{configurable:true,get:()=>prefixedFull});
          document.documentElement.webkitRequestFullscreen=function(){prefixedFull=this;document.dispatchEvent(new Event('webkitfullscreenchange'));};
          document.webkitExitFullscreen=()=>{prefixedFull=null;document.dispatchEvent(new Event('webkitfullscreenchange'));};
        }""")
        await page.locator('#fullscreen').tap();await wait_js(page,'isFullscreen() && !fullscreenBusy')
        assert await page.locator('#fullscreen').get_attribute('aria-label')=='退出全屏'
        await page.locator('#fullscreen').tap();await wait_js(page,'!isFullscreen() && !fullscreenBusy')
        await same_connection()
        checks['prefixed_embedded_browser_fallback']=True
        # A native UI blur during entry/exit must not release control.
        await page.locator('#fullscreen').tap();await wait_js(page,'isFullscreen() && !fullscreenBusy')
        await page.evaluate("window.dispatchEvent(new Event('blur'))")
        await page.wait_for_timeout(200);await same_connection()
        await page.locator('#logout').tap();await wait_js(page,'!isFullscreen() && !fullscreenBusy')
        await same_connection()
        checks['transient_fullscreen_blur_preserves_control']=True
        messages=await page.evaluate('fullscreenMessages')
        assert 'release' not in messages and 'acquire' not in messages and 'stop' not in messages
        checks['no_reconnect_or_release_during_display_changes']=True
        # Genuine page backgrounding still releases even inside the transition window.
        await page.evaluate("""() => {
          Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});
          document.dispatchEvent(new Event('visibilitychange'));
        }""")
        await wait_js(page,'!lease');await page.wait_for_timeout(600)
        assert not await page.evaluate('Boolean(lease)')
        checks['real_background_state_still_releases_control']=True
        await page.evaluate("""() => {delete document.hidden;document.dispatchEvent(new Event('visibilitychange'));}""")
        await wait_js(page,'Boolean(lease)')
        await browser.close()
    report={'passed':all(checks.values()) and not errors,'checks':checks,'page_errors':errors,
            'limitation':'Native API tested in Chromium; OS back represented by document.exitFullscreen. WeChat-specific native shell requires device confirmation.'}
    path=Path(__file__).resolve().parents[1]/'evidence'/'web-fullscreen.json'
    path.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2));assert report['passed']

if __name__=='__main__':asyncio.run(main())
