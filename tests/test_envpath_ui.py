"""Browser regression tests for EnvPath's local presentation controls.

Uses installed Chrome (Playwright channel='chrome'); no downloaded Chromium,
Ollama model, or retained evidence file is needed.
"""
from __future__ import annotations

import contextlib
from datetime import datetime, timezone
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

pytest.importorskip('playwright.sync_api')
from playwright.sync_api import sync_playwright

from holosim.envpath_ui import PAGE


@pytest.fixture(scope='module')
def ui_url():
    token = 'ui-test-token'

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != '/':
                self.send_error(404)
                return
            body = PAGE.replace('__TOKEN__', token).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Security-Policy',
                             f"default-src 'none'; script-src 'nonce-{token}'; style-src 'nonce-{token}'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path != '/api/status':
                self.send_error(404)
                return
            size = int(self.headers.get('Content-Length', '0'))
            self.rfile.read(size)
            body = json.dumps({'entries': 0, 'model': 'test-model',
                               'chain_file': 'isolated-test', 'head_hash': ''}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}/'
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


@pytest.fixture
def page(ui_url):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='chrome', headless=True)
        context = browser.new_context(reduced_motion='reduce')
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(ui_url)
        page.locator('#appearance-toggle').wait_for()
        yield page
        assert not errors, f'Browser JavaScript errors: {errors}'
        context.close()
        browser.close()


def open_options(page):
    page.locator('#appearance-toggle').click()
    assert page.locator('#appearance-panel').is_visible()


def test_options_open_close_and_escape(page):
    open_options(page)
    assert page.locator('#appearance-toggle').get_attribute('aria-expanded') == 'true'
    page.locator('#appearance-close').click()
    assert page.locator('#appearance-panel').is_hidden()
    open_options(page)
    page.keyboard.press('Escape')
    assert page.locator('#appearance-panel').is_hidden()


def test_theme_accent_persistence_and_reset(page):
    open_options(page)
    expand_errors = page.get_by_role('checkbox', name='Automatically expand tool errors')
    assert not expand_errors.is_checked()
    expand_errors.check()
    page.locator('#appearance-theme').select_option('light')
    page.locator('#appearance-accent').fill('#ff3300')
    assert page.locator('html').get_attribute('data-theme') == 'light'
    page.reload()
    open_options(page)
    assert page.locator('#appearance-theme').input_value() == 'light'
    assert expand_errors.is_checked()
    assert page.locator('#appearance-accent').input_value() == '#ff3300'
    page.locator('#appearance-reset').click()
    assert not expand_errors.is_checked()
    assert page.locator('#appearance-theme').input_value() == 'space'
    assert page.evaluate("localStorage.getItem('envpath.appearance.v1')") is None
    page.reload()
    assert page.locator('html').get_attribute('data-theme') == 'space'


@pytest.mark.parametrize('effect', ['off', 'rgb', 'kaleidoscope', 'fractal', 'fractal-kaleidoscope'])
def test_effect_selection_persists(page, effect):
    open_options(page)
    page.locator('#appearance-effect').select_option(effect)
    assert page.locator('#appearance-effect').input_value() == effect
    page.reload()
    open_options(page)
    assert page.locator('#appearance-effect').input_value() == effect


def test_motion_sliders_persist(page):
    open_options(page)
    for name, value in [('speed', '8'), ('brightness', '6'), ('complexity', '7')]:
        page.locator(f'#appearance-{name}').fill(value)
    page.reload()
    open_options(page)
    for name, value in [('speed', '8'), ('brightness', '6'), ('complexity', '7')]:
        assert page.locator(f'#appearance-{name}').input_value() == value


def test_hide_restore_preserves_unsent_draft(page):
    page.locator('#draft-content').fill('unsent draft remains here')
    page.locator('#workspace-hide').click()
    assert page.locator('body').evaluate("e => e.classList.contains('background-view')")
    assert page.locator('#workspace-reveal').is_visible()
    page.locator('#workspace-reveal').click()
    assert not page.locator('body').evaluate("e => e.classList.contains('background-view')")
    assert page.locator('#draft-content').input_value() == 'unsent draft remains here'


def test_h_shortcut_ignores_text_fields(page):
    page.locator('#message').fill('typing')
    page.locator('#message').focus()
    page.keyboard.press('h')
    assert not page.locator('body').evaluate("e => e.classList.contains('background-view')")
    page.locator('#message').evaluate('e => e.blur()')
    page.keyboard.press('h')
    assert page.locator('body').evaluate("e => e.classList.contains('background-view')")
    page.keyboard.press('h')
    assert not page.locator('body').evaluate("e => e.classList.contains('background-view')")


def test_csp_does_not_allow_unsafe_inline(ui_url):
    import urllib.request
    with urllib.request.urlopen(ui_url) as response:
        policy = response.headers['Content-Security-Policy']
    assert 'nonce-' in policy
    assert "'unsafe-inline'" not in policy
    assert "frame-ancestors 'none'" in policy


def test_workspace_resize_by_keyboard_click_and_drag_persists(page):
    divider = page.get_by_role('separator', name='Evidence / Chat')
    divider.focus()
    divider.press('ArrowRight')
    assert divider.get_attribute('aria-valuenow') == '27'
    assert page.locator('#workspace-larger').is_hidden()
    open_options(page)
    page.get_by_role('button', name='Move divider right').click()
    assert divider.get_attribute('aria-valuenow') == '29'
    page.locator('#appearance-close').click()

    bounds = divider.bounding_box()
    x = bounds['x'] + bounds['width'] / 2
    y = bounds['y'] + bounds['height'] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 65, y, steps=5)
    page.mouse.up()
    resized = divider.get_attribute('aria-valuenow')
    assert int(resized) > 29
    page.reload()
    assert divider.get_attribute('aria-valuenow') == resized

    divider.press('Home')
    assert divider.get_attribute('aria-valuenow') == divider.get_attribute('aria-valuemin')
    open_options(page)
    assert page.get_by_role('button', name='Move divider left').is_disabled()


def test_workspace_collapse_restores_panel_and_draft(page):
    draft = page.locator('#draft-content')
    draft.fill('Unsent proposal')
    page.get_by_role('button', name='Draft', exact=True).click()
    assert draft.is_hidden()
    page.get_by_role('button', name='Chat', exact=True).click()
    assert page.get_by_role('button', name='Evidence', exact=True).is_disabled()
    page.get_by_role('button', name='Draft', exact=True).click()
    assert draft.input_value() == 'Unsent proposal'
    assert page.get_by_role('separator', name='Evidence / Draft').is_visible()
    page.reload()
    assert page.locator('#workspace-chat').is_hidden()
    open_options(page)
    page.get_by_role('button', name='Reset layout').click()
    assert page.locator('#workspace-chat').is_visible()


def test_workspace_compact_selection_does_not_replace_desktop_visibility(page):
    page.get_by_role('button', name='Draft', exact=True).click()
    page.set_viewport_size({'width': 390, 'height': 844})
    page.get_by_role('button', name='Draft', exact=True).click()
    assert page.locator('#workspace-chat').is_hidden()
    assert page.locator('#workspace-draft').is_visible()
    assert page.get_by_role('separator').count() == 0
    page.reload()
    assert page.locator('#workspace-draft').is_visible()
    page.set_viewport_size({'width': 1280, 'height': 800})
    page.locator('#workspace-chat').wait_for()
    assert page.locator('#workspace-draft').is_hidden()


@pytest.mark.parametrize('saved', ['broken JSON', '{"version":2}', '{"version":1,"visible":[]}'])
def test_workspace_invalid_layout_recovers(page, saved):
    page.evaluate("(value) => localStorage.setItem('envpath.layout.v1', value)", saved)
    page.reload()
    assert page.get_by_role('separator', name='Evidence / Chat').get_attribute('aria-valuenow') == '25'
    assert page.locator('#workspace-draft').is_visible()


def test_options_and_background_view_restore_keyboard_focus(page):
    options = page.locator('#appearance-toggle')
    options.press('Enter')
    assert page.locator('#options-heading').evaluate('(el) => el === document.activeElement')
    page.locator('#workspace-resize-edge').press('Escape')
    assert options.evaluate('(el) => el === document.activeElement')

    page.locator('#workspace-hide').press('Enter')
    reveal = page.locator('#workspace-reveal')
    assert reveal.evaluate('(el) => el === document.activeElement')
    assert page.locator('main').evaluate('(el) => el.inert')
    reveal.press('Enter')
    assert page.locator('#workspace-hide').evaluate('(el) => el === document.activeElement')
    assert not page.locator('main').evaluate('(el) => el.inert')


@pytest.mark.parametrize('focused, fallback', [
    ('#query', '[data-workspace-pane="evidence"]'),
    ('.workspace-divider', '[data-workspace-pane="chat"]'),
    ('#workspace-resize-edge', '#workspace-reset'),
])
def test_narrow_workspace_moves_focus_to_visible_control(page, focused, fallback):
    if focused == '#workspace-resize-edge':
        open_options(page)
    page.locator(focused).first.focus()
    page.set_viewport_size({'width': 390, 'height': 844})
    page.wait_for_function('(selector) => document.activeElement.matches(selector)', arg=fallback)
    assert page.locator(fallback).is_visible()


def test_touch_workspace_switches_panes_and_resizes(page, ui_url):
    browser = page.context.browser
    with browser.new_context(has_touch=True, viewport={'width': 390, 'height': 844}) as context:
        touch_page = context.new_page()
        touch_page.goto(ui_url)
        touch_page.get_by_role('button', name='Evidence', exact=True).tap()
        assert touch_page.locator('#workspace-evidence').is_visible()
        assert touch_page.locator('#workspace-chat').is_hidden()

        touch_page.set_viewport_size({'width': 1280, 'height': 800})
        touch_page.locator('#appearance-toggle').tap()
        touch_page.get_by_role('button', name='Move divider right').tap()
        divider = touch_page.get_by_role('separator', name='Evidence / Chat')
        assert divider.get_attribute('aria-valuenow') == '27'


def test_rgb_cycles_background_with_workspace_hidden(page):
    page.emulate_media(reduced_motion='no-preference')
    open_options(page)
    page.locator('#appearance-effect').select_option('rgb')
    page.locator('#appearance-close').click()
    page.locator('#workspace-hide').click()

    read_background = '() => getComputedStyle(document.body).backgroundImage'
    first = page.evaluate(read_background)
    assert first.startswith('radial-gradient(')
    page.wait_for_function(
        'first => getComputedStyle(document.body).backgroundImage !== first',
        arg=first,
    )

    page.emulate_media(reduced_motion='reduce')
    page.wait_for_function("() => getComputedStyle(document.body).backgroundImage === 'none'")
    page.locator('#workspace-reveal').click()
    open_options(page)
    assert page.locator('#appearance-effect').input_value() == 'rgb'


@pytest.mark.parametrize('scene', ['stars', 'black-hole', 'electric', 'matrix', 'clock', 'water', 'pixel-eclipse'])
def test_background_scene_persists_and_renders_with_reduced_motion(page, scene):
    page.clock.set_fixed_time(datetime(2026, 1, 1, 15, 20, tzinfo=timezone.utc))
    open_options(page)
    page.locator('#appearance-background').select_option(scene)
    page.reload()
    canvas = page.locator('#workspace-scene')
    assert canvas.is_visible()
    assert page.locator('html').get_attribute('data-background') == scene
    pixels = canvas.evaluate('canvas => canvas.toDataURL()')
    page.locator('#workspace-hide').click()
    assert canvas.is_visible()
    assert canvas.evaluate('canvas => canvas.toDataURL()') == pixels


def test_create_converts_and_downloads_csv_through_envpath(page, tmp_path):
    from holosim.envpath import EnvPathWorkspace, make_server

    chain = tmp_path / 'memory.jsonl'
    server = make_server(EnvPathWorkspace(chain), port=0,
                         projects_file=tmp_path / 'projects.sqlite3')
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        page.goto(f'http://127.0.0.1:{server.server_port}/')
        page.get_by_role('button', name='Create', exact=True).click()
        create = page.get_by_role('region', name='Create')
        field = create.get_by_label('CSV file')
        download = create.get_by_role('button', name='Download JSON')
        preview = create.locator('#csv-preview')
        convert = create.get_by_role('button', name='Convert', exact=True)
        assert not page.locator('#workspace-home').is_visible()
        assert download.is_disabled()

        field.set_input_files({
            'name': 'fixture.csv', 'mimeType': 'text/csv',
            'buffer': b'id,note\n001,"<b>hello, world</b>"\n',
        })
        with page.expect_response(lambda response: response.url.endswith('/api/convert-csv')) as received:
            convert.click()
        result = received.value.json()
        assert result['accepted'] is False
        assert result['write_authority'] == 'NONE'
        assert received.value.request.post_data_json == {
            'text': 'id,note\n001,"<b>hello, world</b>"\n',
        }
        preview.wait_for()
        expected = [{'id': '001', 'note': '<b>hello, world</b>'}]
        assert json.loads(preview.text_content()) == expected
        assert preview.locator('b').count() == 0

        with page.expect_download() as downloaded:
            download.click()
        assert downloaded.value.suggested_filename == 'converted.json'
        expected_bytes = downloaded.value.path().read_bytes()
        assert json.loads(expected_bytes) == expected

        model_requests = []
        page.on('request', lambda request: model_requests.append(request.url)
                if request.url.endswith('/api/chat') else None)
        create.get_by_role('button', name='Use in chat').click()
        assert page.get_by_role('textbox', name='Your message').input_value() == '/convert-csv'
        page.locator('#send').click()
        transcript = page.get_by_role('log', name='Chat transcript')
        chat_preview = transcript.locator('pre[aria-label="JSON preview"]')
        chat_preview.wait_for()
        assert chat_preview.text_content() == result['json']
        assert chat_preview.locator('b').count() == 0
        with page.expect_download() as chat_download:
            transcript.get_by_role('button', name='Download JSON').click()
        assert chat_download.value.path().read_bytes() == expected_bytes

        open_options(page)
        page.get_by_role('checkbox', name='Automatically expand tool errors').check()
        page.locator('#appearance-close').click()
        page.get_by_role('button', name='Create', exact=True).click()
        field.set_input_files({
            'name': 'invalid.csv', 'mimeType': 'text/csv',
            'buffer': b'id,id\n1,2\n',
        })
        convert.click()
        create.get_by_text('CSV column names must be unique.').wait_for()
        assert download.is_disabled()
        assert not preview.is_visible()
        expected_error = create.locator('#csv-status').inner_text()
        create.get_by_role('button', name='Use in chat').click()
        page.locator('#send').click()
        transcript.get_by_text(expected_error, exact=True).wait_for()
        assert transcript.get_by_role('button', name='Download JSON').count() == 1

        page.get_by_role('button', name='Create', exact=True).click()
        field.set_input_files({
            'name': 'invalid-utf8.csv', 'mimeType': 'text/csv',
            'buffer': b'id\n\xff\n',
        })
        convert.click()
        file_error = 'The CSV file must be valid UTF-8.'
        create.get_by_text(file_error, exact=True).wait_for()

        field.set_input_files({
            'name': 'retry.csv', 'mimeType': 'text/csv',
            'buffer': b'id,note\n002,retry payload\n',
        })
        page.route('**/api/convert-csv', lambda route: route.abort(), times=1)
        with page.expect_event('requestfailed', predicate=lambda request: request.url.endswith('/api/convert-csv')):
            convert.click()
        page.wait_for_function("() => !document.querySelector('#csv-convert').disabled")
        request_error = create.locator('#csv-status').inner_text()
        assert request_error and request_error != 'Converting…'
        assert not preview.is_visible()
        convert.click()
        preview.wait_for()
        assert json.loads(preview.text_content()) == [{'id': '002', 'note': 'retry payload'}]
        page.get_by_role('button', name='Home', exact=True).click()
        activity = page.locator('#csv-tool-activity')
        expected_attempts = [
            'CSV to JSON · Create · Succeeded',
            'CSV to JSON · Chat · Succeeded',
            'CSV to JSON · Create · Error',
            'CSV to JSON · Chat · Error',
            'CSV to JSON · Create · Error',
            'CSV to JSON · Create · Error',
            'CSV to JSON · Create · Succeeded',
        ]
        assert activity.locator('summary').all_text_contents() == expected_attempts
        errors = activity.locator('details').filter(has_text='· Error')
        expected_errors = [
            ('Conversion', expected_error),
            ('Conversion', expected_error),
            ('File check', file_error),
            ('Request', request_error),
        ]
        assert errors.count() == len(expected_errors)
        for error_entry, (stage, reason) in zip(errors.all(), expected_errors):
            assert error_entry.get_by_text(f'Stage: {stage}', exact=True).is_visible()
            assert error_entry.get_by_text(reason, exact=True).is_visible()
            error_entry.locator('summary').click()
            assert not error_entry.get_by_text(reason, exact=True).is_visible()
            error_entry.locator('summary').click()
        success_entries = activity.locator('details').filter(has_text='Succeeded')
        assert success_entries.evaluate_all("(entries) => entries.every(entry => !entry.open)")
        assert 'retry payload' not in activity.text_content()
        assert 'hello, world' not in activity.text_content()
        assert 'fixture.csv' not in activity.text_content()

        page.get_by_role('button', name='New chat').click()
        assert activity.locator('summary').all_text_contents() == expected_attempts
        assert not model_requests
        assert not chain.exists()
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)


def test_calendar_navigation_and_holosim_branding(page):
    page.set_viewport_size({"width": 390, "height": 844})
    local_leap_day = page.evaluate("() => new Date(2028, 1, 29, 12).getTime()")
    page.clock.set_fixed_time(datetime.fromtimestamp(local_leap_day / 1000, timezone.utc))
    calendar = page.get_by_role("region", name="Calendar")
    navigation = page.get_by_role("navigation", name="EnvPath sections")
    open_calendar = navigation.get_by_role("button", name="Calendar")
    month = page.locator("#calendar-month")
    dates = page.locator("#calendar-days time")
    today = page.locator('#calendar-days [aria-current="date"]')

    assert page.title() == "EnvPath · Holo/Sim"
    assert page.locator("#envpath-sidebar .platform-name").inner_text() == "Holo/Sim"
    assert not calendar.is_visible()
    open_calendar.press("Enter")
    assert calendar.is_visible()
    assert not page.locator("#workspace-home").is_visible()
    assert open_calendar.get_attribute("aria-current") == "page"
    assert page.evaluate("() => document.activeElement.id") == "calendar-heading"
    assert month.get_attribute("datetime") == "2028-02"
    assert dates.count() == 29
    assert today.get_attribute("datetime") == "2028-02-29"

    calendar.get_by_role("button", name="Next month").click()
    assert month.get_attribute("datetime") == "2028-03"
    assert dates.count() == 31
    assert today.count() == 0
    calendar.get_by_role("button", name="Previous month").click()
    assert month.get_attribute("datetime") == "2028-02"
    calendar.get_by_role("button", name="Previous month").click()
    assert month.get_attribute("datetime") == "2028-01"
    calendar.get_by_role("button", name="Today").click()
    assert today.get_attribute("datetime") == "2028-02-29"
    assert page.evaluate("() => document.documentElement.scrollWidth === innerWidth")

    navigation.get_by_role("button", name="Home").click()
    assert not calendar.is_visible()
    assert page.locator("#workspace-home").is_visible()


def test_local_time_display_updates_in_reduced_motion(page):
    clock = page.locator('#envpath-time')
    assert clock.is_visible()
    page.clock.set_fixed_time(datetime(2026, 1, 1, 15, 20, tzinfo=timezone.utc))
    page.wait_for_function("() => document.getElementById('envpath-time').dateTime === '2026-01-01T15:20:00.000Z'")
    open_options(page)
    page.locator('#appearance-background').select_option('clock')
    canvas = page.locator('#workspace-scene')
    frame = canvas.evaluate('el => el.toDataURL()')
    first = clock.inner_text()
    page.clock.set_fixed_time(datetime(2026, 1, 1, 15, 20, 1, tzinfo=timezone.utc))
    page.wait_for_function("() => document.getElementById('envpath-time').dateTime === '2026-01-01T15:20:01.000Z'")
    assert clock.inner_text() != first
    assert canvas.evaluate('el => el.toDataURL()') == frame
    page.clock.set_fixed_time(datetime(2026, 1, 1, 15, 21, tzinfo=timezone.utc))
    page.wait_for_function("() => document.getElementById('envpath-time').dateTime === '2026-01-01T15:21:00.000Z'")
    assert canvas.evaluate('el => el.toDataURL()') != frame


def test_water_responds_to_pointer_and_respects_reduced_motion(page):
    page.emulate_media(reduced_motion='no-preference')
    open_options(page)
    page.locator('#appearance-background').select_option('water')
    page.locator('#appearance-close').click()
    canvas = page.locator('#workspace-scene')
    page.mouse.move(760, 370)
    page.wait_for_function("() => document.getElementById('workspace-scene').style.transform.includes('translate')")
    assert page.evaluate('() => waterRipples.length > 0')
    assert canvas.evaluate("el => getComputedStyle(el).pointerEvents") == 'none'
    page.emulate_media(reduced_motion='reduce')
    page.wait_for_function("() => document.getElementById('workspace-scene').style.transform === '' && waterRipples.length === 0")
    frame = canvas.evaluate('el => el.toDataURL()')
    page.mouse.move(160, 300)
    assert canvas.evaluate('el => el.toDataURL()') == frame


def test_black_hole_disk_uses_accent_color(page):
    open_options(page)
    page.locator('#appearance-background').select_option('black-hole')
    canvas = page.locator('#workspace-scene')
    original = canvas.evaluate('canvas => canvas.toDataURL()')
    page.locator('#appearance-accent').fill('#ff5500')
    assert canvas.evaluate('canvas => canvas.toDataURL()') != original


def test_black_hole_disk_cycles_color_in_rgb_mode(page):
    page.emulate_media(reduced_motion='no-preference')
    open_options(page)
    page.locator('#appearance-background').select_option('black-hole')
    page.evaluate('''() => {
        const ctx = document.getElementById('workspace-scene').getContext('2d');
        const stroke = ctx.stroke.bind(ctx);
        window.diskColors = new Set();
        ctx.stroke = (...args) => {
            window.diskColors.add(ctx.strokeStyle);
            return stroke(...args);
        };
    }''')
    page.locator('#appearance-effect').select_option('rgb')
    page.wait_for_function('() => window.diskColors.size >= 3')
    assert page.locator('#holo-fractal-field').is_hidden()


def test_matrix_rain_uses_slim_glyphs_and_rgb_streams(page):
    open_options(page)
    page.locator('#appearance-background').select_option('matrix')
    page.evaluate('''() => {
        const ctx = document.getElementById('workspace-scene').getContext('2d');
        const fillText = ctx.fillText.bind(ctx);
        window.rainColors = new Set();
        ctx.fillText = (glyph, x, y, width) => {
            window.rainColors.add(ctx.fillStyle);
            window.rainGlyphWidth = width;
            fillText(glyph, x, y, width);
        };
    }''')
    page.locator('#appearance-effect').select_option('rgb')
    assert page.evaluate('window.rainColors.size') == 2
    assert page.evaluate('window.rainGlyphWidth') == 8

    page.emulate_media(reduced_motion='no-preference')
    page.wait_for_function('() => window.rainColors.size > 4')


@pytest.mark.parametrize('width', [390, 1280])
def test_binary_matrix_streams_decode_with_reduced_motion(page, width):
    page.set_viewport_size({'width': width, 'height': 800})
    open_options(page)
    page.evaluate('''() => {
        const ctx = document.getElementById('workspace-scene').getContext('2d');
        const fillText = ctx.fillText.bind(ctx);
        window.binaryText = [];
        ctx.fillText = (text, x, y, maxWidth) => {
            window.binaryText.push([text, x, y]);
            return fillText(text, x, y, maxWidth);
        };
    }''')
    page.locator('#appearance-background').select_option('binary-matrix')
    rendered = page.evaluate('window.binaryText')
    columns = {}
    for bit, x, y in rendered:
        assert bit in {'0', '1'}
        columns.setdefault(x, []).append((y, bit))
    message = 'Holo/Sim Continuity Engine'
    groups = [''.join(bit for _, bit in sorted(rows)) for _, rows in sorted(columns.items())]
    assert all(len(group) == 8 for group in groups)
    decoded = bytes(int(group, 2) for group in groups).decode('ascii')
    assert decoded[:len(message)] == message
    assert decoded == (message * (len(decoded) // len(message) + 1))[:len(decoded)]

    page.reload()
    assert page.locator('html').get_attribute('data-background') == 'binary-matrix'
    page.locator('#workspace-hide').click()
    assert page.locator('#workspace-scene').is_visible()


def test_microphone_recording_stays_in_envpath_browser(page, tmp_path):
    from holosim.envpath import EnvPathWorkspace, make_server

    chain = tmp_path / 'memory.jsonl'
    server = make_server(EnvPathWorkspace(chain), port=0,
                         projects_file=tmp_path / 'projects.sqlite3')
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        posts = []
        page.on('request', lambda request: posts.append(request.url)
                if request.method == 'POST' and not request.url.endswith('/api/status') else None)
        page.goto(f'http://127.0.0.1:{server.server_port}/')
        page.evaluate("""() => {
          let denied = false;
          navigator.mediaDevices.getUserMedia = async () => {
            if (!denied) {
              denied = true;
              throw new DOMException('Permission denied', 'NotAllowedError');
            }
            const context = new AudioContext();
            const oscillator = context.createOscillator();
            const destination = context.createMediaStreamDestination();
            oscillator.connect(destination);
            window.testMicTrack = destination.stream.getAudioTracks()[0];
            oscillator.start();
            await context.resume();
            return destination.stream;
          };
        }""")
        page.get_by_role('button', name='Create', exact=True).click()
        record = page.get_by_role('button', name='Record', exact=True)
        stop = page.get_by_role('button', name='Stop', exact=True)
        download = page.get_by_role('button', name='Download audio')
        status = page.locator('#microphone-status')
        assert download.is_disabled()
        record.click()
        status.filter(has_text='Microphone permission denied.').wait_for()
        record.click()
        status.filter(has_text='Recording…').wait_for()
        page.wait_for_function("() => testMicTrack.readyState === 'live'")
        preview = page.locator('#microphone-preview')
        # Give the real encoder enough samples to produce playable audio.
        page.wait_for_timeout(350)
        stop.click()
        assert page.evaluate('testMicTrack.readyState') == 'ended'
        preview.wait_for()
        preview.evaluate('(audio) => audio.play()')
        page.wait_for_function("() => document.querySelector('#microphone-preview').currentTime > 0")
        with page.expect_download() as received:
            download.click()
        audio = received.value
        assert audio.suggested_filename == 'recording.webm'
        assert audio.path().read_bytes().startswith(bytes.fromhex('1a45dfa3'))

        page.get_by_role('button', name='Home', exact=True).click()
        page.get_by_role('button', name='New chat').click()
        activity = page.locator('#microphone-tool-activity')
        assert activity.locator('summary').all_text_contents() == [
            'Microphone · Create · Error', 'Microphone · Create · Succeeded',
        ]
        activity.locator('summary').first.click()
        assert activity.get_by_text('Microphone permission denied.', exact=True).is_visible()
        assert not posts
        assert not chain.exists()
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)


def test_screen_recording_finishes_when_browser_stops_sharing(page, tmp_path):
    from holosim.envpath import EnvPathWorkspace, make_server

    chain = tmp_path / 'memory.jsonl'
    server = make_server(EnvPathWorkspace(chain), port=0,
                         projects_file=tmp_path / 'projects.sqlite3')
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        posts = []
        page.on('request', lambda request: posts.append(request.url)
                if request.method == 'POST' and not request.url.endswith('/api/status') else None)
        page.goto(f'http://127.0.0.1:{server.server_port}/')
        page.evaluate("""() => {
          const start = MediaRecorder.prototype.start;
          MediaRecorder.prototype.start = function () {
            this.addEventListener('dataavailable', event => {
              if (event.data.size) window.screenVideoEncoded = true;
            });
            return start.call(this, 100);
          };
          navigator.mediaDevices.getDisplayMedia = async options => {
            window.screenOptions = options;
            if (!window.screenPickerOpened) {
              window.screenPickerOpened = true;
              throw new DOMException('Cancelled', 'NotAllowedError');
            }
            const canvas = document.createElement('canvas');
            canvas.width = canvas.height = 64;
            const ctx = canvas.getContext('2d');
            const stream = canvas.captureStream(30);
            window.testScreenTrack = stream.getVideoTracks()[0];
            let frame = 0;
            const draw = setInterval(() => {
              ctx.fillStyle = frame++ % 2 ? 'blue' : 'red';
              ctx.fillRect(0, 0, 64, 64);
            }, 33);
            testScreenTrack.addEventListener('ended', () => clearInterval(draw));
            return stream;
          };
        }""")
        page.get_by_role('button', name='Create', exact=True).click()
        record = page.get_by_role('button', name='Record screen')
        download = page.get_by_role('button', name='Download video')
        status = page.locator('#screen-status')
        assert download.is_disabled()
        record.click()
        status.filter(has_text='Screen sharing was cancelled or denied.').wait_for()
        record.click()
        status.filter(has_text='Recording…').wait_for()
        assert page.evaluate('() => screenOptions') == {'video': True, 'audio': False}

        # Wait for the encoder before simulating the browser's Stop sharing action.
        page.wait_for_function("() => window.screenVideoEncoded === true")
        page.evaluate("() => testScreenTrack.dispatchEvent(new Event('ended'))")
        preview = page.locator('#screen-preview')
        preview.wait_for()
        assert page.evaluate('() => testScreenTrack.readyState') == 'ended'
        preview.evaluate('(video) => video.play()')
        page.wait_for_function("() => document.querySelector('#screen-preview').currentTime > 0")
        with page.expect_download() as received:
            download.click()
        video = received.value
        assert video.suggested_filename == 'screen-recording.webm'
        assert video.path().read_bytes().startswith(bytes.fromhex('1a45dfa3'))

        page.get_by_role('button', name='Home', exact=True).click()
        page.get_by_role('button', name='New chat').click()
        activity = page.locator('#screen-tool-activity')
        assert activity.locator('summary').all_text_contents() == [
            'Screen · Create · Error', 'Screen · Create · Succeeded',
        ]
        activity.locator('summary').first.click()
        assert activity.get_by_text('Screen sharing was cancelled or denied.').is_visible()
        assert not posts
        assert not chain.exists()
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)


def test_pixel_eclipse_rgb_changes_the_scene(page):
    page.emulate_media(reduced_motion='no-preference')
    open_options(page)
    page.locator('#appearance-background').select_option('pixel-eclipse')
    page.locator('#appearance-effect').select_option('rgb')
    canvas = page.locator('#workspace-scene')
    first = canvas.evaluate('canvas => canvas.toDataURL()')
    page.wait_for_function(
        "first => document.getElementById('workspace-scene').toDataURL() !== first",
        arg=first,
        timeout=5000,
    )
    assert canvas.evaluate('canvas => canvas.toDataURL()') != first


def test_create_h_stack_round_trip_evaluation_and_rejected_input(page, tmp_path):
    from holosim.envpath import EnvPathWorkspace, make_server
    from holosim.h_stack import compile_source, pack_program

    chain = tmp_path / 'missing' / 'memory.jsonl'
    def denied(*args, **kwargs):
        raise AssertionError('model must not be called')
    server = make_server(EnvPathWorkspace(chain), port=0, transport=denied,
                         projects_file=tmp_path / 'projects.sqlite3')
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        page.goto(f'http://127.0.0.1:{server.server_port}/')
        page.get_by_role('button', name='Create', exact=True).click()
        panel = page.locator('#h-stack-panel')
        panel.locator('summary').click()
        field = panel.get_by_label('Input', exact=True)
        output = panel.get_by_label('Output', exact=True)
        operation = panel.get_by_label('Operation')
        run = panel.get_by_role('button', name='Run operation')
        reuse = panel.get_by_role('button', name='Use output as input')
        status = panel.locator('#h-stack-status')

        def invoke():
            with page.expect_response(lambda r: r.url.endswith('/api/h-stack')) as received:
                run.click()
            page.wait_for_function("!document.getElementById('h-stack-run').disabled")
            return received.value

        artifact = compile_source(field.input_value())
        assert invoke().ok
        assert output.input_value() == artifact.decode()
        reuse.click()
        assert operation.input_value() == 'pack'
        assert field.input_value() == artifact.decode()
        assert invoke().ok
        binary = pack_program(artifact)
        assert output.input_value() == binary.hex()
        assert 'Output: 51 bytes' in panel.locator('#h-stack-metadata').text_content()
        reuse.click()
        assert operation.input_value() == 'execute-binary'
        assert invoke().ok
        observed = json.loads(output.input_value())
        assert observed['final_state'] == 7
        assert [r['accepted'] for r in observed['receipts']] == [True, False, True]
        assert observed['accepted'] is False
        assert reuse.is_disabled()

        operation.select_option('unpack')
        assert output.input_value() == ''
        assert invoke().ok
        assert output.input_value() == artifact.decode()
        reuse.click()
        operation.select_option('decompile')
        assert invoke().ok
        assert compile_source(output.input_value()) == artifact

        operation.select_option('compile')
        field.fill('state 9223372036854775807\ninvariant state >= 0\ntransition subtract -1\n')
        assert invoke().ok
        reuse.click()
        operation.select_option('execute')
        assert invoke().ok
        assert '"final_state":9223372036854775808' in output.input_value()

        field.fill('{}')
        assert output.input_value() == ''
        assert invoke().status == 400
        assert output.input_value() == ''
        assert reuse.is_disabled()
        assert 'Result ready' not in status.text_content()
        assert not chain.parent.exists()
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)
