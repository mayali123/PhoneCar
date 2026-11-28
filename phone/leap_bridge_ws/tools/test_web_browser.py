#!/usr/bin/env python3
"""Browser QA against the isolated --serve PTY rig, never the physical car."""
import asyncio
import json
from pathlib import Path
from playwright.async_api import async_playwright


async def wait_js(page, expression, timeout=6000):
    deadline = asyncio.get_running_loop().time()+timeout/1000
    while asyncio.get_running_loop().time() < deadline:
        if await page.evaluate(expression): return
        await asyncio.sleep(.05)
    raise AssertionError('Timed out: '+expression)


async def main():
    output = Path(__file__).resolve().parents[1]/'evidence'
    checks = {}; errors = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path='/usr/bin/google-chrome', headless=True,
                                          args=['--no-sandbox'])
        context = await browser.new_context(viewport={'width': 844, 'height': 390},
                                            is_mobile=True, has_touch=True, device_scale_factor=2)
        page = await context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        await page.goto('http://127.0.0.1:18877')
        assert await page.locator('#login').count() == 0
        checks['no_password_required'] = True
        await wait_js(page, "Boolean(lease)")
        await page.screenshot(path=str(output/'web-reference-landscape.png'), full_page=True)
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert await page.evaluate('document.documentElement.scrollHeight <= innerHeight')
        checks['landscape_fits_without_scrolling'] = True
        await wait_js(page, "document.body.classList.contains('armed')")
        cdp = await context.new_cdp_session(page)
        linear = await page.locator('#linear-pad').bounding_box()
        angular = await page.locator('#angular-pad').bounding_box()
        finger1 = {'id': 1, 'x': linear['x']+linear['width']/2, 'y': linear['y']+linear['height']*.15}
        finger2 = {'id': 2, 'x': angular['x']+angular['width']*.15, 'y': angular['y']+angular['height']/2}
        await cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [finger1]})
        await cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [finger1, finger2]})
        await wait_js(page, "Number(document.querySelector('#linear-value').textContent) > 0.1 && Number(document.querySelector('#angular-value').textContent) > 0.4")
        checks['two_finger_independent_control'] = True
        # Browser toolbar height changes must not revoke a held command or move the pads.
        await page.set_viewport_size({'width': 844, 'height': 420})
        await page.wait_for_timeout(150)
        assert await page.evaluate("Boolean(lease) && values.linear > .9 && values.angular > .9")
        after = await page.locator('#linear-pad').bounding_box()
        assert abs(after['x']-linear['x']) < 1 and abs(after['y']-linear['y']) < 1
        await page.set_viewport_size({'width': 844, 'height': 390})
        checks['toolbar_resize_preserves_held_axes'] = True
        await page.locator('#linear-pad').focus()
        await page.locator('#angular-pad').focus()
        assert await page.evaluate("values.linear > .9 && values.angular > .9")
        checks['focus_change_preserves_held_axes'] = True
        # Withhold downstream state updates briefly; upstream 20 Hz commands continue.
        await page.evaluate("""() => {
          window.restoreStateHandler = ws.onmessage;
          window.delayedState = null;
          ws.onmessage = event => {
            if (JSON.parse(event.data).type === 'state') window.delayedState = event;
            else window.restoreStateHandler(event);
          };
        }""")
        await page.wait_for_timeout(320)
        assert await page.evaluate("Boolean(lease) && values.linear > .9")
        await page.evaluate("() => { ws.onmessage = window.restoreStateHandler; if (window.delayedState) ws.onmessage(window.delayedState); }")
        await wait_js(page, "document.body.classList.contains('armed') && Number(document.querySelector('#linear-value').textContent) > 0.1")
        checks['brief_state_delay_preserves_control'] = True
        # A passive viewer's focus/resize events must never stop the controller.
        viewer = await context.new_page()
        await viewer.goto('http://127.0.0.1:18877')
        await viewer.wait_for_timeout(150)
        await viewer.evaluate("window.dispatchEvent(new Event('blur'))")
        await viewer.wait_for_timeout(150)
        assert await page.evaluate("Boolean(lease) && values.linear > .9")
        await viewer.close()
        checks['passive_viewer_does_not_stop_owner'] = True
        # CDP touchEnd names the contacts being lifted, not the remaining ones.
        await cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': [finger1]})
        await wait_js(page, "Number(document.querySelector('#linear-value').textContent) === 0 && Number(document.querySelector('#angular-value').textContent) > 0.4")
        checks['release_one_axis_preserves_other'] = True
        await cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
        await wait_js(page, "Number(document.querySelector('#angular-value').textContent) === 0")
        checks['release_all_axes_stops'] = True
        await page.locator('#stop').click()
        await wait_js(page, "Boolean(lease) && values.linear===0 && values.angular===0")
        checks['stop_rearms_at_zero'] = True
        await wait_js(page, "document.body.classList.contains('armed')")
        await page.evaluate("window.dispatchEvent(new Event('blur'))")
        await wait_js(page, "!document.body.classList.contains('armed')")
        checks['blur_revokes_control'] = True
        await page.evaluate("window.dispatchEvent(new Event('focus'))")
        await wait_js(page, "document.body.classList.contains('armed')")
        await context.set_offline(True)
        await wait_js(page, "!document.body.classList.contains('armed')", timeout=3000)
        await context.set_offline(False)
        await wait_js(page, "Boolean(lease)", timeout=12000)
        assert await page.evaluate('values.linear===0 && values.angular===0')
        checks['network_reconnect_automatically_at_zero'] = True
        await page.set_viewport_size({'width': 390, 'height': 844})
        await page.screenshot(path=str(output/'web-reference-portrait.png'), full_page=True)
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        checks['portrait_no_horizontal_overflow'] = True
        assert await page.evaluate("document.body.classList.contains('rotated') && document.querySelector('main').clientWidth > document.querySelector('main').clientHeight")
        await wait_js(page, "document.body.classList.contains('armed')")
        linear = await page.locator('#linear-pad').bounding_box()
        angular = await page.locator('#angular-pad').bounding_box()
        # Clockwise-rotated canvas: local up is screen right; local left is screen up.
        finger1 = {'id': 3, 'x': linear['x']+linear['width']*.85, 'y': linear['y']+linear['height']/2}
        finger2 = {'id': 4, 'x': angular['x']+angular['width']/2, 'y': angular['y']+angular['height']*.15}
        await cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [finger1]})
        await cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [finger1, finger2]})
        await wait_js(page, "Number(document.querySelector('#linear-value').textContent) > 0.1 && Number(document.querySelector('#angular-value').textContent) > 0.4")
        checks['rotated_two_finger_positive_directions'] = True
        finger1['x'] = linear['x']+linear['width']*.15
        finger2['y'] = angular['y']+angular['height']*.85
        await cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [finger1, finger2]})
        await wait_js(page, "Number(document.querySelector('#linear-value').textContent) < -0.1 && Number(document.querySelector('#angular-value').textContent) < -0.4")
        checks['rotated_two_finger_negative_directions'] = True
        await cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': [finger1]})
        await wait_js(page, "Number(document.querySelector('#linear-value').textContent) === 0 && Number(document.querySelector('#angular-value').textContent) < -0.4")
        checks['rotated_release_one_axis'] = True
        await cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
        await wait_js(page, "Number(document.querySelector('#angular-value').textContent) === 0")
        await page.set_viewport_size({'width': 844, 'height': 390})
        await wait_js(page, "Boolean(lease) && values.linear===0 && values.angular===0")
        checks['orientation_change_keeps_connection_at_zero'] = True
        # Browser rejection must preserve a usable landscape fallback.
        await page.evaluate("() => { document.documentElement.requestFullscreen = async () => { throw new Error('not supported'); }; }")
        await page.locator('#fullscreen').click()
        await wait_js(page, "Boolean(lease)")
        checks['fullscreen_rejection_fallback'] = True
        await wait_js(page, "document.body.classList.contains('armed')")
        await page.locator('#logout').click()
        await wait_js(page, "!document.body.classList.contains('armed')")
        checks['back_button_stops'] = True
        await browser.close()
    report = {'passed': all(checks.values()) and not errors, 'checks': checks, 'page_errors': errors}
    (output/'web-browser.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))
    assert report['passed']


if __name__ == '__main__': asyncio.run(main())
