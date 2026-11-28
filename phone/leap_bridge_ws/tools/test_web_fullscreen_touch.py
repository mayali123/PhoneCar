#!/usr/bin/env python3
"""Touch movement must work even if a browser drops compatibility Pointer moves.

Run only against the isolated PTY rig on 18877, never the physical car.
"""
import asyncio
import json
from pathlib import Path

from playwright.async_api import async_playwright
from test_web_browser import wait_js


async def main():
    checks, errors, completed = {}, [], False
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path='/usr/bin/google-chrome', headless=True, args=['--no-sandbox'])
        context = await browser.new_context(viewport={'width': 844, 'height': 390}, is_mobile=True, has_touch=True)
        page = await context.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        try:
            await page.goto('http://127.0.0.1:18877')
            await wait_js(page, 'Boolean(lease)')
            original_session = await page.evaluate('session')
            await page.locator('#fullscreen').tap()
            await wait_js(page, 'isFullscreen() && !fullscreenBusy && Boolean(lease)')
            # Emulate a vendor browser ceasing Pointer moves while delivering Touch moves.
            await page.evaluate("""() => {
                window.droppedPointerMoves = 0;
                document.addEventListener('pointermove', e => {
                    if (e.pointerType === 'touch') {
                        droppedPointerMoves++; e.stopImmediatePropagation();
                    }
                }, true);
            }""")
            cdp = await context.new_cdp_session(page)
            async def touch(kind, points):
                await cdp.send('Input.dispatchTouchEvent', {'type': kind, 'touchPoints': points})
            async def center(axis, identifier):
                r = await page.locator('#' + axis + '-pad').bounding_box()
                return {'id': identifier, 'x': r['x'] + r['width']/2, 'y': r['y'] + r['height']/2}

            for scale in [1, .65]:
                # CSS scaling must not change the physical-to-logical control mapping.
                await page.locator('#linear-pad').evaluate('(e,s)=>e.style.transform=`scale(${s})`', scale)
                for sign in [1, -1]:
                    finger = await center('linear', 1)
                    await touch('touchStart', [finger])
                    assert await page.evaluate('values.linear === 0')
                    finger['y'] -= sign * 19 * scale
                    await touch('touchMove', [finger])
                    await page.wait_for_timeout(200)
                    checks[f'fullscreen_linear_{sign}_scale_{scale}'] = await page.evaluate(f'values.linear === {sign} && Math.abs(Number($("linear-value").textContent) - {sign} * .15) < .001')
                    await touch('touchEnd', [])
                    await wait_js(page, 'values.linear === 0')
            assert all(checks.values()), checks
            await page.locator('#linear-pad').evaluate('e=>e.style.transform=""')
            linear, angular = await center('linear', 1), await center('angular', 2)
            await touch('touchStart', [linear, angular])
            linear['y'] -= 19; angular['x'] -= 32
            await touch('touchMove', [linear, angular])
            await wait_js(page, 'values.linear === 1 && values.angular === 1')
            # CDP touchEnd identifies the contacts being lifted.
            await touch('touchEnd', [linear])
            await wait_js(page, 'values.linear === 0 && values.angular === 1')
            checks['independent_finger_release'] = True
            angular['x'] -= 150
            await touch('touchMove', [angular])
            assert await page.evaluate('values.angular === 1')
            checks['move_outside_pad_keeps_axis'] = True
            await touch('touchCancel', [])
            await wait_js(page, 'values.linear === 0 && values.angular === 0')
            checks['real_cancel_zeros_both_axes'] = True
            checks['pointer_drop_exercised'] = await page.evaluate('droppedPointerMoves > 0')
            checks['fullscreen_preserves_session'] = await page.evaluate('session') == original_session
            await page.locator('#fullscreen').tap()
            await wait_js(page, '!isFullscreen() && !fullscreenBusy')
            # Mouse input remains independent of the touch identifiers.
            r = await center('linear', 1)
            await page.mouse.move(r['x'], r['y']); await page.mouse.down()
            await page.mouse.move(r['x'], r['y'] - 19)
            await wait_js(page, 'values.linear === 1')
            await page.mouse.up()
            await wait_js(page, 'values.linear === 0')
            checks['mouse_drag_and_release'] = True
            completed = True
        finally:
            await browser.close()
            report = {'passed': completed and bool(checks) and all(checks.values()) and not errors,
                      'checks': checks, 'page_errors': errors,
                      'limitation': 'Chromium touch emulation checks event handling; actual Quark fullscreen still needs device confirmation.'}
            out = Path(__file__).resolve().parents[1] / 'evidence' / 'web-fullscreen-touch.json'
            out.write_text(json.dumps(report, indent=2) + '\n')
            print(json.dumps(report, indent=2))
        assert report['passed']


if __name__ == '__main__':
    asyncio.run(main())
