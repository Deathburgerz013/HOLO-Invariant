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
            panel.locator('#h-stack-run:enabled').wait_for(state='visible')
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


def test_universe_workspace_navigation_and_controls(page):
    navigation = page.get_by_role("navigation", name="EnvPath sections")
    button = navigation.get_by_role("button", name="Universe", exact=True)
    assert button.count() == 1
    panel = page.get_by_role("region", name="Universe")
    assert panel.is_hidden()
    page.locator("#query").fill("Unsent research draft")
    button.click()
    assert panel.is_visible()
    assert page.locator("#workspace-home").is_hidden()
    assert button.get_attribute("aria-current") == "page"
    assert page.locator("#universe-canvas").is_visible()
    assert panel.get_by_text("Simulated star field", exact=True).is_visible()
    objects = page.locator("#universe-object")
    assert objects.locator("option").count() == 128
    coordinates = page.locator("#universe-coordinates")
    initial = coordinates.inner_text()
    objects.select_option(index=1)
    selected = coordinates.inner_text()
    assert selected != initial
    assert all(axis in selected for axis in ("X:", "Y:", "Z:"))
    assert page.locator("#universe-play").get_attribute("aria-pressed") == "false"
    page.locator("#universe-zoom").fill("2")
    page.locator("#universe-yaw").fill("45")
    assert coordinates.inner_text() == selected
    page.locator("#universe-camera-reset").click()
    assert float(page.locator("#universe-zoom").input_value()) == 1
    assert float(page.locator("#universe-yaw").input_value()) == 0
    navigation.get_by_role("button", name="Home", exact=True).click()
    assert panel.is_hidden()
    assert page.locator("#query").input_value() == "Unsent research draft"


def test_universe_playback_and_isolation(page):
    page.clock.install()
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    storage = page.evaluate("() => [JSON.stringify(localStorage), JSON.stringify(sessionStorage)]")
    page.locator("#universe-open").click()
    play = page.locator("#universe-play")
    time = page.locator("#universe-time")
    coordinates = page.locator("#universe-coordinates")
    initial = coordinates.inner_text()
    assert time.inner_text() == "0.0 s"
    play.click()
    page.clock.run_for(500)
    assert float(time.inner_text().split()[0]) > 0
    assert coordinates.inner_text() != initial
    play.click()
    paused = time.inner_text()
    page.clock.run_for(500)
    assert time.inner_text() == paused
    page.locator("#universe-time-reset").click()
    assert time.inner_text() == "0.0 s"
    assert coordinates.inner_text() == initial
    play.click()
    page.clock.run_for(200)
    page.locator("#home-open").click()
    assert play.get_attribute("aria-pressed") == "false"
    page.locator("#universe-open").click()
    paused = time.inner_text()
    page.clock.run_for(500)
    assert time.inner_text() == paused
    assert requests == []
    assert page.evaluate("() => [JSON.stringify(localStorage), JSON.stringify(sessionStorage)]") == storage


def test_universe_pointer_interaction(page):
    import math
    import re
    page.locator("#universe-open").click()
    canvas = page.locator("#universe-canvas")
    objects = page.locator("#universe-object")
    coordinates = page.locator("#universe-coordinates")
    initial = coordinates.inner_text()
    original = objects.input_value()
    x, y, z = map(float, re.findall(r"[XYZ]:\s*(-?\d+(?:\.\d+)?)", initial))
    box = canvas.bounding_box()
    pitch = math.radians(28)
    depth = y * math.sin(pitch) + z * math.cos(pitch)
    scale = min(box["width"], box["height"]) * 0.42 * 3.8 / (3.8 - depth)
    sx = box["x"] + box["width"] / 2 + x * scale
    sy = box["y"] + box["height"] / 2 - (y * math.cos(pitch) - z * math.sin(pitch)) * scale
    objects.select_option(index=1)
    page.mouse.click(sx, sy)
    assert objects.input_value() == original
    assert coordinates.inner_text() == initial
    cx = box["x"] + box["width"] / 2
    cy = box["y"] + box["height"] / 2
    page.mouse.move(cx, cy)
    page.mouse.down()
    page.mouse.move(cx + 60, cy + 30, steps=6)
    page.mouse.up()
    assert float(page.locator("#universe-yaw").input_value()) != 0
    assert float(page.locator("#universe-pitch").input_value()) != 28
    assert coordinates.inner_text() == initial


def test_universe_responsive_layout(page):
    page.set_viewport_size({"width": 1380, "height": 756})
    page.locator("#universe-open").click()
    canvas = page.locator("#universe-canvas")
    viewport = page.locator(".universe-viewport")
    controls = page.locator(".universe-controls")
    assert abs(canvas.bounding_box()["height"] - viewport.bounding_box()["height"]) <= 3
    assert abs(controls.bounding_box()["height"] - viewport.bounding_box()["height"]) <= 3
    assert controls.evaluate("(element) => element.scrollHeight > element.clientHeight")
    assert controls.evaluate("(element) => element.scrollWidth <= element.clientWidth + 1")
    assert controls.evaluate("(element) => getComputedStyle(element).overflowY") == "auto"
    page.locator("#universe-time-reset").scroll_into_view_if_needed()
    page.locator("#universe-time-reset").click()
    page.set_viewport_size({"width": 390, "height": 844})
    assert canvas.bounding_box()["width"] <= 390
    assert controls.bounding_box()["y"] >= viewport.bounding_box()["y"] + viewport.bounding_box()["height"] - 1


def test_universe_display_controls(page):
    page.locator("#universe-open").click()
    grid = page.locator("#universe-grid")
    labels = page.locator("#universe-labels")
    coords = page.locator("#universe-coordinates").inner_text()
    assert grid.is_checked()
    assert not labels.is_checked()
    page.evaluate("""() => {
        const ctx=document.getElementById("universe-canvas").getContext("2d");
        window.universeTrace=[];
        for(const name of ["setTransform","beginPath","moveTo","lineTo","arc","stroke","fill","fillText","fillRect"]) {
            const original=ctx[name];
            ctx[name]=function(...args){
                if(name==="setTransform")window.universeTrace=[];
                window.universeTrace.push([name,args]);
                return original.apply(this,args);
            };
        }
    }""")
    def trace():
        return page.evaluate("() => window.universeTrace")
    def texts(operations):
        return [args[0] for name,args in operations if name == "fillText"]
    page.locator("#universe-zoom").dispatch_event("input")
    initial = trace()
    assert set(texts(initial)) == {"X", "Y", "Z", "Holo-001"}
    assert any(name == "lineTo" for name,args in initial)
    grid.uncheck()
    assert texts(trace()) == ["Holo-001"]
    assert not any(name == "lineTo" for name,args in trace())
    grid.check()
    assert trace() == initial
    labels.check()
    assert set(texts(trace())) == {"X", "Y", "Z"} | {f"Holo-{n:03d}" for n in range(1,129)}
    labels.uncheck()
    assert trace() == initial
    assert page.locator("#universe-coordinates").inner_text() == coords
    assert page.locator("#universe-time").inner_text() == "0.0 s"


def test_universe_follow_selected_star(page):
    page.clock.install()
    page.locator("#universe-open").click()
    focus = page.locator("#universe-focus")
    canvas = page.locator("#universe-canvas")
    coords = page.locator("#universe-coordinates")
    page.evaluate("""() => {
        const ctx=document.getElementById("universe-canvas").getContext("2d");
        const arc=ctx.arc;
        ctx.arc=function(...args){window.universeMarker=args.slice(0,2);return arc.apply(this,args);};
    }""")
    def centered():
        x,y = page.evaluate("() => window.universeMarker")
        box = canvas.bounding_box()
        return abs(x-box["width"]/2) < 1 and abs(y-box["height"]/2) < 1
    assert not focus.is_checked()
    initial = coords.inner_text()
    focus.check()
    assert centered()
    assert coords.inner_text() == initial
    page.locator("#universe-object").select_option(index=19)
    assert centered()
    moving = coords.inner_text()
    page.locator("#universe-play").click()
    page.clock.run_for(500)
    assert coords.inner_text() != moving
    assert centered()
    page.locator("#universe-play").click()
    page.locator("#universe-camera-reset").click()
    assert not focus.is_checked()
    assert not centered()


def test_universe_fullscreen(page):
    page.locator("#universe-open").click()
    button = page.locator("#universe-fullscreen")
    assert button.get_attribute("aria-pressed") == "false"
    if not page.evaluate("() => document.fullscreenEnabled"):
        assert button.is_disabled()
        return
    coords = page.locator("#universe-coordinates").inner_text()
    button.click()
    page.wait_for_function("() => document.fullscreenElement?.id === \"universe-panel\"")
    assert button.get_attribute("aria-pressed") == "true"
    assert page.locator("#universe-coordinates").inner_text() == coords
    button.click()
    page.wait_for_function("() => document.fullscreenElement === null")
    assert button.get_attribute("aria-pressed") == "false"
    button.click()
    page.wait_for_function("() => document.fullscreenElement?.id === \"universe-panel\"")
    page.locator("#universe-close").click()
    page.wait_for_function("() => document.fullscreenElement === null")
    assert page.locator("#universe-panel").is_hidden()


def test_maps_workspace_navigation_and_measurement(page):
    navigation = page.get_by_role("navigation", name="EnvPath sections")
    button = navigation.get_by_role("button", name="Maps", exact=True)
    assert button.count() == 1
    panel = page.get_by_role("region", name="Maps")
    assert panel.is_hidden()
    page.locator("#query").fill("Unsent research draft")
    button.click()
    assert panel.is_visible()
    assert page.locator("#maps-canvas").is_visible()
    assert button.get_attribute("aria-current") == "page"
    assert panel.get_by_text("Geographic coordinate grid", exact=True).is_visible()
    markers = page.locator("#maps-marker")
    assert markers.locator("option").count() == 0
    for name, longitude in (("Origin", "0"), ("East", "1")):
        page.locator("#maps-name").fill(name)
        page.locator("#maps-latitude").fill("0")
        page.locator("#maps-longitude").fill(longitude)
        page.locator("#maps-add").click()
    assert markers.locator("option").count() == 2
    assert abs(float(page.locator("#maps-distance").inner_text().split()[0]) - 111.195) < 0.01
    navigation.get_by_role("button", name="Home", exact=True).click()
    assert panel.is_hidden()
    assert page.locator("#query").input_value() == "Unsent research draft"


def _add_map_marker(page, name, lat, lon):
    page.locator("#maps-name").fill(name)
    page.locator("#maps-latitude").fill(str(lat))
    page.locator("#maps-longitude").fill(str(lon))
    page.locator("#maps-add").click()


def test_maps_distance_boundaries(page):
    page.locator("#maps-open").click()
    distance = page.locator("#maps-distance")
    _add_map_marker(page, "A", 0, 179)
    _add_map_marker(page, "B", 0, -179)
    assert distance.inner_text() == "222.390 km"
    _add_map_marker(page, "A reversed", 0, 179)
    assert distance.inner_text() == "222.390 km"
    _add_map_marker(page, "Same point", 0, 179)
    assert distance.inner_text() == "0.000 km"
    _add_map_marker(page, "Antipode", 0, -1)
    assert distance.inner_text() == "20015.114 km"


def test_maps_rejects_invalid_markers(page):
    page.locator("#maps-open").click()
    markers = page.locator("#maps-marker")
    _add_map_marker(page, "Valid", 90, 180)
    assert markers.locator("option").count() == 1
    for name, lat, lon in (("Invalid", 91, 0), ("Invalid", -91, 0), ("Invalid", 0, 181), ("Invalid", 0, -181), ("", 0, 0), ("Invalid", "", 0)):
        _add_map_marker(page, name, lat, lon)
        assert markers.locator("option").count() == 1
        assert "valid latitude and longitude" in page.locator("#maps-status").inner_text()
    assert page.locator("#maps-distance").inner_text() == "Add two markers."


def test_maps_pointer_navigation(page):
    page.locator("#maps-open").click()
    canvas = page.locator("#maps-canvas")
    box = canvas.bounding_box()
    scale = min(box["width"]/360, box["height"]/180)
    cx = box["x"] + box["width"]/2
    cy = box["y"] + box["height"]/2
    page.mouse.click(cx+10*scale, cy-20*scale)
    assert abs(float(page.locator("#maps-latitude").input_value()) - 20) < 0.1
    assert abs(float(page.locator("#maps-longitude").input_value()) - 10) < 0.1
    _add_map_marker(page, "First", 20, 10)
    _add_map_marker(page, "Second", -20, -30)
    box = canvas.bounding_box()
    scale = min(box["width"]/360, box["height"]/180)
    cx = box["x"] + box["width"]/2
    cy = box["y"] + box["height"]/2
    page.mouse.click(cx+10*scale, cy-20*scale)
    assert page.locator("#maps-marker").input_value() == "1"
    coords = page.locator("#maps-coordinates").inner_text()
    page.locator("#maps-center").click()
    page.locator("#maps-zoom").fill("4")
    box = canvas.bounding_box()
    scale = min(box["width"]/360, box["height"]/180)
    cx = box["x"] + box["width"]/2
    cy = box["y"] + box["height"]/2
    page.mouse.move(cx, cy)
    page.mouse.down()
    page.mouse.move(cx+60, cy+30, steps=6)
    page.mouse.up()
    assert page.locator("#maps-coordinates").inner_text() == coords
    page.locator("#maps-reset").click()
    assert page.locator("#maps-zoom").input_value() == "1"
    page.locator("#maps-remove").click()
    assert page.locator("#maps-marker").locator("option").count() == 1


def test_maps_workspace_isolation(page):
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    storage = page.evaluate("() => [JSON.stringify(localStorage), JSON.stringify(sessionStorage)]")
    page.locator("#maps-open").click()
    _add_map_marker(page, "Temporary", 45, -120)
    page.locator("#home-open").click()
    page.locator("#maps-open").click()
    assert page.locator("#maps-marker").locator("option").count() == 1
    assert requests == []
    assert page.evaluate("() => [JSON.stringify(localStorage), JSON.stringify(sessionStorage)]") == storage
    page.reload()
    page.locator("#maps-open").click()
    assert page.locator("#maps-marker").locator("option").count() == 0


def test_maps_geographic_land_layer(page):
    page.locator("#maps-open").click()
    land = page.locator("#maps-land")
    assert land.is_checked()
    assert page.get_by_text("Natural Earth (1:110m land)", exact=True).is_visible()
    canvas = page.locator("#maps-canvas")
    def pixel(lat, lon):
        return canvas.evaluate("""(c,p)=>{
            const r=c.getBoundingClientRect();
            const scale=Math.min(r.width/360,r.height/180);
            const x=Math.round((r.width/2+p[1]*scale)*c.width/r.width);
            const y=Math.round((r.height/2-p[0]*scale)*c.height/r.height);
            return Array.from(c.getContext("2d").getImageData(x,y,1,1).data);
        }""", [lat,lon])
    continent = pixel(39,-101)
    ocean = pixel(-17,-139)
    assert continent != ocean
    land.uncheck()
    assert pixel(39,-101) == pixel(-17,-139)
    land.check()
    assert pixel(39,-101) == continent


def test_maps_land_across_antimeridian(page):
    page.locator("#maps-open").click()
    canvas = page.locator("#maps-canvas")
    def pixel(lat, lon, center_lon):
        return canvas.evaluate("""(c,p)=>{
            const r=c.getBoundingClientRect();
            const scale=Math.min(r.width/360,r.height/180)*Number(document.getElementById("maps-zoom").value);
            const offset=((p[1]-p[2]+180)%360+360)%360-180;
            const x=Math.round((r.width/2+offset*scale)*c.width/r.width);
            const y=Math.round((r.height/2-(p[0]-57)*scale)*c.height/r.height);
            return Array.from(c.getContext("2d").getImageData(x,y,1,1).data);
        }""", [lat,lon,center_lon])
    for center_lon in (179,-179):
        _add_map_marker(page, "Seam", 57, center_lon)
        page.locator("#maps-center").click()
        page.locator("#maps-zoom").fill("4")
        west_land = pixel(66,173,center_lon)
        east_land = pixel(66,-163,center_lon)
        west_ocean = pixel(48,173,center_lon)
        east_ocean = pixel(48,-163,center_lon)
        assert west_land == east_land
        assert west_ocean == east_ocean
        assert west_land != west_ocean


def test_maps_marker_capacity(page):
    page.locator("#maps-open").click()
    page.locator("#maps-land").uncheck()
    page.evaluate("""() => {
        for(let i=0;i<129;i++){
            document.getElementById("maps-name").value="Marker "+i;
            document.getElementById("maps-latitude").value="0";
            document.getElementById("maps-longitude").value=String(i);
            document.getElementById("maps-add").click();
        }
    }""")
    markers = page.locator("#maps-marker")
    values = markers.locator("option").evaluate_all("(options) => options.map(o=>o.value)")
    assert len(values) == len(set(values)) == 128
    assert "Marker limit reached" in page.locator("#maps-status").inner_text()
    page.locator("#maps-remove").click()
    assert markers.locator("option").count() == 127
    _add_map_marker(page, "Replacement", 0, 129)
    assert markers.locator("option").count() == 128
    assert markers.input_value() not in values


def test_maps_responsive_layout(page):
    page.set_viewport_size({"width":1380,"height":756})
    page.locator("#maps-open").click()
    canvas = page.locator("#maps-canvas")
    viewport = page.locator(".maps-viewport")
    controls = page.locator(".maps-controls")
    assert abs(canvas.bounding_box()["height"]-viewport.bounding_box()["height"]) <= 3
    assert controls.evaluate("(e) => e.scrollWidth <= e.clientWidth + 1")
    assert controls.evaluate("(e) => getComputedStyle(e).overflowY") == "auto"
    page.set_viewport_size({"width":390,"height":844})
    assert canvas.bounding_box()["width"] <= 390
    assert controls.bounding_box()["y"] >= viewport.bounding_box()["y"] + viewport.bounding_box()["height"] - 1


def test_tools_observation_discovery(page):
    from holosim.envpath_fact_check import propose_observed_condition
    source = """  {"observations":[{"x":0,"y":0,"result":0}]}  """
    window = {"low":0,"high":2}
    expected = propose_observed_condition(source.encode(), window=window)
    requests = []
    def respond(route):
        requests.append(route.request.post_data_json)
        assert route.request.headers["x-envpath-token"] == "ui-test-token"
        route.fulfill(json=expected)
    page.route("**/api/observation-discovery", respond)
    navigation = page.get_by_role("navigation", name="EnvPath sections")
    button = navigation.get_by_role("button", name="Tools", exact=True)
    assert button.count() == 1
    panel = page.get_by_role("region", name="Tools")
    assert panel.is_hidden()
    page.locator("#query").fill("Unsent draft")
    button.click()
    assert panel.is_visible()
    assert requests == []
    assert button.get_attribute("aria-current") == "page"
    page.locator("#tools-discovery-source").fill(source)
    page.locator("#tools-discovery-low").fill("0")
    page.locator("#tools-discovery-high").fill("2")
    page.locator("#tools-discovery-run").click()
    output = page.locator("#tools-discovery-output")
    output.wait_for(state="visible")
    assert json.loads(output.text_content()) == expected
    assert requests == [{"source":source,"window":window}]
    assert "154" in page.locator("#tools-discovery-summary").inner_text()
    assert "62" in page.locator("#tools-discovery-summary").inner_text()
    assert "(1, 2)" in page.locator("#tools-discovery-proposal").inner_text()
    page.locator("#tools-discovery-source").fill("{}")
    assert output.is_hidden()
    navigation.get_by_role("button", name="Home", exact=True).click()
    assert panel.is_hidden()
    assert page.locator("#query").input_value() == "Unsent draft"


def test_tools_discovery_stale_response(page):
    from holosim.envpath_fact_check import propose_observed_condition
    first = json.dumps({"observations":[{"x":0,"y":0,"result":0}]})
    second = json.dumps({"observations":[{"x":0,"y":0,"result":0},{"x":1,"y":2,"result":3}]})
    window = {"low":0,"high":2}
    held = []
    def respond(route):
        source = route.request.post_data_json["source"]
        if source == first:
            held.append(route)
        else:
            route.fulfill(json=propose_observed_condition(source.encode(), window=window))
    page.route("**/api/observation-discovery", respond)
    page.locator("#tools-open").click()
    source = page.locator("#tools-discovery-source")
    run = page.locator("#tools-discovery-run")
    source.fill(first)
    with page.expect_request("**/api/observation-discovery"):
        run.click()
    source.fill(second)
    run.click()
    output = page.locator("#tools-discovery-output")
    output.wait_for(state="visible")
    latest = json.loads(output.text_content())
    assert latest == propose_observed_condition(second.encode(), window=window)
    assert len(held) == 1
    with page.expect_response("**/api/observation-discovery") as response:
        held[0].fulfill(json=propose_observed_condition(first.encode(), window=window))
    response.value.finished()
    page.evaluate("() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
    assert json.loads(output.text_content()) == latest


def test_tools_discovery_failed_response(page):
    page.route("**/api/observation-discovery", lambda route: route.fulfill(status=400, json={"error":"Invalid observations"}))
    page.locator("#tools-open").click()
    page.locator("#tools-discovery-source").fill("{}")
    page.locator("#tools-discovery-run").click()
    page.wait_for_function("() => document.getElementById(\"tools-discovery-status\").textContent.includes(\"Examination failed\")")
    assert page.locator("#tools-discovery-output").is_hidden()
    assert page.locator("#tools-discovery-run").is_enabled()
    assert "Invalid observations" in page.locator("#tools-discovery-status").inner_text()


def test_tools_discovery_no_distinction(page):
    from holosim.envpath_fact_check import propose_observed_condition
    source = json.dumps({"observations":[{"x":0,"y":0,"result":0},{"x":1,"y":2,"result":3}]})
    expected = propose_observed_condition(source.encode(), window={"low":0,"high":2})
    page.route("**/api/observation-discovery", lambda route: route.fulfill(json=expected))
    page.locator("#tools-open").click()
    page.locator("#tools-discovery-source").fill(source)
    page.locator("#tools-discovery-run").click()
    output = page.locator("#tools-discovery-output")
    output.wait_for(state="visible")
    result = json.loads(output.text_content())
    assert result == expected
    assert result["proposal"]["reason"] == "NO_DISTINCTION"
    assert result["proposal"]["choice"] is None
    assert set(result["proposal"]["survivors"]) == {"x+y","y+x"}
    assert result["proposal"]["ranked"] == 7
    assert "NO_DISTINCTION" in page.locator("#tools-discovery-proposal").inner_text()
    assert result["accepted"] is False
    assert result["truth_claimed"] is False


def test_tools_set_records(page):
    import hashlib
    from holosim.interpretation_set_receipt import InterpretationSetReceipt
    supplied = {"observation_id":"control","universe":["A","B","C"],"prior_set":["A","B"],"subtract_receipts":[{"member":"B","evidence_receipt_hash":"e1"}],"evidence_receipt_hashes":["e1"]}
    source = "  " + json.dumps(supplied) + "  "
    receipt = InterpretationSetReceipt("control",["A","B"],{},supplied["subtract_receipts"],evidence_receipt_hashes=["e1"])
    expected = {"input_sha256":hashlib.sha256(source.encode()).hexdigest(),"partition":receipt.membership_partition(universe=supplied["universe"])}
    requests = []
    def respond(route):
        requests.append(route.request.post_data_json)
        assert route.request.headers["x-envpath-token"] == "ui-test-token"
        route.fulfill(json=expected)
    page.route("**/api/set-records", respond)
    page.locator("#tools-open").click()
    discovery = page.locator("#tools-discovery-source")
    discovery.fill("Unsent observations")
    page.locator("#tools-set-records-open").click()
    assert discovery.is_hidden()
    assert requests == []
    entry = page.locator("#tools-set-records-source")
    entry.fill(source)
    page.locator("#tools-set-records-run").click()
    output = page.locator("#tools-set-records-output")
    output.wait_for(state="visible")
    assert json.loads(output.text_content()) == expected
    assert requests == [{"source":source}]
    for group, value in (("members","A"),("nonmembers","B"),("unresolved","C")):
        assert page.locator("#tools-set-records-"+group).inner_text() == value
    entry.fill("{}")
    assert output.is_hidden()
    page.locator("#tools-discovery-open").click()
    assert discovery.is_visible()
    assert discovery.input_value() == "Unsent observations"


def test_tools_set_records_stale_response(page):
    import hashlib
    from holosim.interpretation_set_receipt import InterpretationSetReceipt
    def source_for(identity):
        return json.dumps({"observation_id":identity,"universe":["A","B"],"prior_set":["A"],"subtract_receipts":[],"evidence_receipt_hashes":[]})
    def result_for(source):
        identity = json.loads(source)["observation_id"]
        return {"input_sha256":hashlib.sha256(source.encode()).hexdigest(),"partition":InterpretationSetReceipt(identity,["A"],{},[]).membership_partition(universe=["A","B"])}
    first, second = source_for("first"), source_for("second")
    held = []
    def respond(route):
        source = route.request.post_data_json["source"]
        if source == first:
            held.append(route)
        else:
            route.fulfill(json=result_for(source))
    page.route("**/api/set-records", respond)
    page.locator("#tools-open").click()
    page.locator("#tools-set-records-open").click()
    source = page.locator("#tools-set-records-source")
    run = page.locator("#tools-set-records-run")
    output = page.locator("#tools-set-records-output")
    source.fill(first)
    with page.expect_request("**/api/set-records"):
        run.click()
    page.locator("#tools-discovery-open").click()
    page.locator("#tools-set-records-open").click()
    assert output.is_hidden()
    assert run.is_enabled()
    assert source.input_value() == first
    source.fill(second)
    run.click()
    output.wait_for(state="visible")
    assert json.loads(output.text_content()) == result_for(second)
    assert len(held) == 1
    with page.expect_response("**/api/set-records") as response:
        held[0].fulfill(json=result_for(first))
    response.value.finished()
    page.evaluate("() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
    assert json.loads(output.text_content()) == result_for(second)


def test_tools_set_records_rejects_authority(page):
    from holosim.interpretation_set_receipt import InterpretationSetReceipt
    partition = InterpretationSetReceipt("control",["A"],{},[]).membership_partition(universe=["A"])
    partition["write_authority"] = "GRANTED"
    page.route("**/api/set-records", lambda route: route.fulfill(json={"input_sha256":"0"*64,"partition":partition}))
    page.locator("#tools-open").click()
    page.locator("#tools-set-records-open").click()
    page.locator("#tools-set-records-source").fill("{}")
    page.locator("#tools-set-records-run").click()
    page.wait_for_function("() => document.getElementById(\"tools-set-records-status\").textContent.includes(\"Examination failed\")")
    assert page.locator("#tools-set-records-output").is_hidden()
    assert page.locator("#tools-set-records-result").is_hidden()
    assert page.locator("#tools-set-records-run").is_enabled()
    assert "Unexpected membership result" in page.locator("#tools-set-records-status").inner_text()


def test_progress_workspace_graph(page):
    import hashlib
    a,b,c,d = [character*40 for character in "abcd"]
    def observation(parent,child,identity,count,platform):
        result = {"raw_sha256":identity*64,"receipt_sha256":identity*64,"bytes":100,"base_commit":parent,"head_commit":child,"reported_environment":{"python":"3.13.5","platform":platform,"machine":"x86_64"},"reported_tree_status":"OBSERVED","reported_collection_status":"PRESERVED","reported_collection_reason":None,"reported_added_count":0,"reported_missing_count":0,"reported_run_outcome":"success","reported_runtime_status":"UNAVAILABLE" if count is None else "RECORDED_ROWS","reported_runtime_reason":"ARTIFACT_NOT_FOUND" if count is None else None}
        if count is not None:
            result.update(reported_runtime_counts={"no_failure_error_or_skip":count,"failure":0,"error":0,"skipped":0,"xfail_marker":0},reported_runtime_row_count=count,reported_junit_sha256=identity*64)
        return result
    first = observation(a,b,"1",100,"Linux")
    second = observation(c,d,"2",110,"Windows")
    unavailable = observation(c,d,"3",None,"Linux")
    edges = [{"base_commit":a,"head_commit":b,"coverage":"RECEIPT_PRESENT","observations":[first],"distinct_receipt_hashes":1},{"base_commit":b,"head_commit":c,"coverage":"NO_ARCHIVED_RECEIPT","observations":[],"distinct_receipt_hashes":0},{"base_commit":c,"head_commit":d,"coverage":"RECEIPT_PRESENT","observations":[second,unavailable],"distinct_receipt_hashes":2}]
    expected = {"type":"repository_progress_history","version":1,"base_commit":a,"head_commit":d,"comparison_scope":"FIRST_PARENT_ADJACENT_EDGES","archive_receipts":3,"archive_bytes":300,"edges":edges,"missing_edge_count":1,"other_receipts":[],"semantic_progress":"NOT_EVALUATED","capability_change":"NOT_EVALUATED","interpretation_notice":"Bounded reported observations.","accepted":False,"truth_claimed":False,"write_authority":"NONE","execution_authority":"NONE"}
    expected["history_sha256"] = hashlib.sha256(json.dumps(expected,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    requests = []
    def respond(route):
        requests.append(route.request.post_data_json)
        assert route.request.headers["x-envpath-token"] == "ui-test-token"
        route.fulfill(json=expected)
    page.route("**/api/progress-history",respond)
    page.locator("#query").fill("Unsent draft")
    assert page.locator("#progress-open").count() == 1
    page.locator("#progress-open").click()
    assert requests == []
    page.locator("#progress-base").fill(a)
    page.locator("#progress-head").fill(d)
    page.locator("#progress-run").click()
    output = page.locator("#progress-output")
    output.wait_for(state="visible")
    assert json.loads(output.text_content()) == expected
    assert requests == [{"base_sha":a,"head_sha":d}]
    assert page.locator("#progress-chart .progress-point").count() == 2
    assert page.locator("#progress-chart .progress-gap").count() == 1
    assert page.locator("#progress-chart .progress-unavailable").count() == 1
    assert page.locator("#progress-observations button").count() == 3
    page.locator("#progress-environment").select_option(json.dumps(["Windows","3.13.5","x86_64"],separators=(",",":")))
    assert page.locator("#progress-chart .progress-point").count() == 1
    assert page.locator("#progress-chart .progress-unavailable").count() == 0
    page.locator("#progress-environment").select_option("")
    page.locator("#progress-metric").select_option("reported_added_count")
    assert page.locator("#progress-chart .progress-point").count() == 3
    assert page.locator("#progress-chart .progress-unavailable").count() == 0
    page.locator("#progress-observations button").last.click()
    assert json.loads(page.locator("#progress-detail").text_content()) == unavailable
    page.locator("#progress-head").fill(c)
    assert output.is_hidden()
    assert page.locator("#progress-chart .progress-point").count() == 0
    page.get_by_role("navigation",name="EnvPath sections").get_by_role("button",name="Home",exact=True).click()
    assert page.locator("#query").input_value() == "Unsent draft"


def _empty_progress_report(commit):
    import hashlib
    result = {"type":"repository_progress_history","version":1,"base_commit":commit,"head_commit":commit,"comparison_scope":"FIRST_PARENT_ADJACENT_EDGES","archive_receipts":0,"archive_bytes":0,"edges":[],"missing_edge_count":0,"other_receipts":[],"semantic_progress":"NOT_EVALUATED","capability_change":"NOT_EVALUATED","interpretation_notice":"Bounded history.","accepted":False,"truth_claimed":False,"write_authority":"NONE","execution_authority":"NONE"}
    result["history_sha256"] = hashlib.sha256(json.dumps(result,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return result


def test_progress_stale_response(page):
    first,second = "a"*40,"b"*40
    held = []
    def respond(route):
        commit = route.request.post_data_json["base_sha"]
        if commit == first:
            held.append(route)
        else:
            route.fulfill(json=_empty_progress_report(commit))
    page.route("**/api/progress-history",respond)
    page.locator("#progress-open").click()
    base,head,run = [page.locator("#progress-"+name) for name in ("base","head","run")]
    base.fill(first)
    head.fill(first)
    with page.expect_request("**/api/progress-history"):
        run.click()
    page.locator("#home-open").click()
    page.locator("#progress-open").click()
    assert base.input_value() == head.input_value() == first
    assert run.is_enabled()
    base.fill(second)
    head.fill(second)
    run.click()
    output = page.locator("#progress-output")
    output.wait_for(state="visible")
    assert json.loads(output.text_content()) == _empty_progress_report(second)
    assert len(held) == 1
    with page.expect_response("**/api/progress-history") as response:
        held[0].fulfill(json=_empty_progress_report(first))
    response.value.finished()
    page.evaluate("() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
    assert json.loads(output.text_content()) == _empty_progress_report(second)


def test_progress_rejects_authority(page):
    identity = "a"*40
    result = _empty_progress_report(identity)
    result["write_authority"] = "GRANTED"
    page.route("**/api/progress-history",lambda route:route.fulfill(json=result))
    page.locator("#progress-open").click()
    page.locator("#progress-base").fill(identity)
    page.locator("#progress-head").fill(identity)
    page.locator("#progress-run").click()
    page.wait_for_function("() => document.getElementById(\"progress-status\").textContent.includes(\"Inspection failed\")")
    assert page.locator("#progress-output").is_hidden()
    assert page.locator("#progress-result").is_hidden()
    assert page.locator("#progress-run").is_enabled()


def test_library_workspace_browser(page,tmp_path):
    import subprocess
    from holosim.library_git import build_committed_library, retrieve_committed_library
    repo = tmp_path/"repo"
    repo.mkdir()
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL).decode().strip()
    git("init")
    git("config","user.name","Test")
    git("config","user.email","test@example.invalid")
    raw = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\n# Observation\nquantum measurement\n".encode("utf-8")
    for name in ("A.md","B.md"):
        (repo/name).write_bytes(raw)
    git("add","A.md","B.md")
    git("commit","-m","Spine sources")
    commit = git("rev-parse","HEAD")
    paths = ["A.md","B.md"]
    receipt = build_committed_library(repo,commit,paths)
    retrieval = retrieve_committed_library(repo,commit,paths,receipt,"quantum",limit=5)
    scope = {"type":"envpath_library_scope","version":1,"commit":commit,"paths":paths,"accepted":False,"truth_claimed":False,"write_authority":"NONE","execution_authority":"NONE"}
    requests = []
    def respond(route):
        endpoint = route.request.url.rsplit("/",1)[-1]
        requests.append((endpoint,route.request.post_data_json))
        assert route.request.headers["x-envpath-token"] == "ui-test-token"
        route.fulfill(json={"library-scope":scope,"library-index":receipt,"library-retrieve":retrieval}[endpoint])
    page.route("**/api/library-*",respond)
    page.locator("#query").fill("Unsent draft")
    page.locator("#library-open").click()
    page.locator("#library-paths input").first.wait_for()
    assert requests == [("library-scope",{})]
    assert page.locator("#library-commit").inner_text() == commit
    assert page.locator("#library-paths input").count() == 2
    page.get_by_label("A.md",exact=True).check()
    page.get_by_label("B.md",exact=True).check()
    page.locator("#library-index-run").click()
    index_output = page.locator("#library-index-output")
    index_output.wait_for(state="visible")
    assert json.loads(index_output.text_content()) == receipt
    assert requests[-1] == ("library-index",{"commit":commit,"paths":paths})
    assert page.locator("#library-documents").get_by_text("A.md",exact=True).is_visible()
    page.locator("#library-check-run").click()
    page.wait_for_function("() => document.getElementById(\"library-status\").textContent.includes(\"reconstruction matched\")")
    assert json.loads(index_output.text_content()) == receipt
    assert requests[-1] == ("library-index",{"commit":commit,"paths":paths})
    page.locator("#library-query").fill("quantum")
    page.locator("#library-retrieve-run").click()
    result = page.locator("#library-retrieval-output")
    result.wait_for(state="visible")
    assert json.loads(result.text_content()) == retrieval
    assert requests[-1] == ("library-retrieve",{"commit":commit,"paths":paths,"library_sha256":receipt["receipt_sha256"],"query":"quantum","limit":5})
    assert page.locator("#library-matches").get_by_text("quantum measurement",exact=False).count() >= 1
    page.locator("#library-query").fill("other")
    assert result.is_hidden()
    assert index_output.is_visible()
    page.get_by_label("B.md",exact=True).uncheck()
    assert index_output.is_hidden()
    assert page.locator("#library-retrieve-run").is_disabled()
    page.locator("#home-open").click()
    assert page.locator("#query").input_value() == "Unsent draft"


def _library_browser_receipt(commit,path):
    from holosim.canonical import stable_hash
    from holosim.library import AUTHORITY, build_library
    raw = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\n# Observation\nquantum\n".encode("utf-8")
    result = {"type":"bounded_committed_spine_library","version":1,"scope":"EXPLICIT_COMMITTED_BLOBS","commit":commit,"objects":[{"path":path,"mode":"100644","object_id":"b"*40}],"index":build_library({path:raw}),**AUTHORITY}
    result["receipt_sha256"] = stable_hash(result)
    return result


def test_library_workspace_stale_response(page):
    from holosim.library import AUTHORITY
    commit = "a"*40
    scope = {"type":"envpath_library_scope","version":1,"commit":commit,"paths":["A.md","B.md"],**AUTHORITY}
    first,second = [_library_browser_receipt(commit,path) for path in scope["paths"]]
    held = []
    def respond(route):
        if route.request.url.endswith("/library-scope"):
            route.fulfill(json=scope)
        elif route.request.post_data_json["paths"] == ["A.md"]:
            held.append(route)
        else:
            route.fulfill(json=second)
    page.route("**/api/library-*",respond)
    page.locator("#library-open").click()
    page.get_by_label("A.md",exact=True).check()
    with page.expect_request("**/api/library-index"):
        page.locator("#library-index-run").click()
    page.locator("#home-open").click()
    page.locator("#library-open").click()
    page.get_by_label("B.md",exact=True).check()
    page.locator("#library-index-run").click()
    output = page.locator("#library-index-output")
    output.wait_for(state="visible")
    assert json.loads(output.text_content()) == second
    assert len(held) == 1
    with page.expect_response("**/api/library-index") as response:
        held[0].fulfill(json=first)
    response.value.finished()
    page.evaluate("() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
    assert json.loads(output.text_content()) == second


def test_library_workspace_rejects_authority(page):
    from holosim.library import AUTHORITY
    commit = "a"*40
    scope = {"type":"envpath_library_scope","version":1,"commit":commit,"paths":["A.md"],**AUTHORITY}
    receipt = _library_browser_receipt(commit,"A.md")
    receipt["index"]["write_authority"] = "GRANTED"
    page.route("**/api/library-scope",lambda route:route.fulfill(json=scope))
    page.route("**/api/library-index",lambda route:route.fulfill(json=receipt))
    page.locator("#library-open").click()
    page.get_by_label("A.md",exact=True).check()
    page.locator("#library-index-run").click()
    page.wait_for_function("() => document.getElementById(\"library-status\").textContent.includes(\"Examination failed\")")
    assert page.locator("#library-index-output").is_hidden()
    assert page.locator("#library-retrieve-run").is_disabled()
    assert page.locator("#library-index-run").is_enabled()


def test_rail_library_workspace_browser(page,tmp_path):
    import subprocess
    from holosim.library import AUTHORITY
    from holosim.library_git import build_committed_library
    from holosim.library_rail import build_committed_rail_library, retrieve_committed_rail_library
    repo = tmp_path/"repo"
    repo.mkdir()
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL).decode().strip()
    git("init")
    git("config","user.name","Test")
    git("config","user.email","test@example.invalid")
    raw = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\n| }=======|\n| | quantum measurement\n| }=======|\n| | quantum evidence\ndetached claim\n| | further evidence\n| }=======|\n".encode("utf-8")
    (repo/"A.md").write_bytes(raw)
    git("add","A.md")
    git("commit","-m","Rail source")
    commit = git("rev-parse","HEAD")
    paths = ["A.md"]
    scope = {"type":"envpath_library_scope","version":1,"commit":commit,"paths":paths,**AUTHORITY}
    receipt = build_committed_rail_library(repo,commit,paths)
    retrieval = retrieve_committed_rail_library(repo,commit,paths,receipt,"quantum",limit=5)
    document = build_committed_library(repo,commit,paths)
    requests = []
    def respond(route):
        endpoint = route.request.url.rsplit("/",1)[-1]
        requests.append((endpoint,route.request.post_data_json))
        route.fulfill(json={"library-scope":scope,"library-rail-index":receipt,"library-rail-retrieve":retrieval,"library-index":document}[endpoint])
    page.route("**/api/library-*",respond)
    page.locator("#library-open").click()
    page.get_by_label("A.md",exact=True).check()
    mode = page.locator("#library-mode")
    assert mode.input_value() == "documents"
    mode.select_option("compartments")
    page.locator("#library-index-run").click()
    output = page.locator("#library-index-output")
    output.wait_for(state="visible")
    assert json.loads(output.text_content()) == receipt
    assert requests[-1] == ("library-rail-index",{"commit":commit,"paths":paths})
    assert "2 compartments" in page.locator("#library-index-summary").inner_text()
    detail = json.loads(page.locator("#library-document-detail").text_content())
    assert detail["frames"] == receipt["rail_index"]["documents"][0]["frames"]
    page.locator("#library-check-run").click()
    page.wait_for_function("() => document.getElementById(\"library-status\").textContent.includes(\"reconstruction matched\")")
    page.locator("#library-query").fill("quantum")
    page.locator("#library-retrieve-run").click()
    result = page.locator("#library-retrieval-output")
    result.wait_for(state="visible")
    assert json.loads(result.text_content()) == retrieval
    assert requests[-1] == ("library-rail-retrieve",{"commit":commit,"paths":paths,"rail_library_sha256":receipt["receipt_sha256"],"query":"quantum","limit":5})
    assert page.locator("#library-matches .library-match").count() == 2
    assert "CONTAINS_DETACHED_TEXT" in page.locator("#library-matches").inner_text()
    assert "quantum measurement" in page.locator("#library-matches").inner_text()
    mode.select_option("documents")
    assert output.is_hidden() and result.is_hidden()
    assert page.locator("#library-retrieve-run").is_disabled()
    assert page.get_by_label("A.md",exact=True).is_checked()
    page.locator("#library-index-run").click()
    output.wait_for(state="visible")
    assert json.loads(output.text_content()) == document
    assert requests[-1] == ("library-index",{"commit":commit,"paths":paths})


def _rail_library_browser_receipts():
    from holosim.canonical import stable_hash
    from holosim.library import AUTHORITY, build_library
    from holosim.library_rail import build_rail_library, retrieve_rail_library
    commit,path = "a"*40,"A.md"
    raw = "\u2588\u2020\u2588 Holo/Sim \u2588\u2020\u2588\n| }=======|\n| | quantum\n| }=======|\n".encode("utf-8")
    sources = {path:raw}
    objects = [{"path":path,"mode":"100644","object_id":"b"*40}]
    document = {"type":"bounded_committed_spine_library","version":1,"scope":"EXPLICIT_COMMITTED_BLOBS","commit":commit,"objects":objects,"index":build_library(sources),**AUTHORITY}
    document["receipt_sha256"] = stable_hash(document)
    rail = {"type":"bounded_committed_rail_library","version":1,"scope":"EXPLICIT_COMMITTED_COMPARTMENTS","commit":commit,"objects":objects,"library_sha256":document["receipt_sha256"],"rail_index":build_rail_library(sources),**AUTHORITY}
    rail["receipt_sha256"] = stable_hash(rail)
    retrieval = {"type":"bounded_committed_rail_library_retrieval","version":1,"commit":commit,"rail_library_sha256":rail["receipt_sha256"],"retrieval":retrieve_rail_library(sources,rail["rail_index"],"quantum"),**AUTHORITY}
    retrieval["receipt_sha256"] = stable_hash(retrieval)
    scope = {"type":"envpath_library_scope","version":1,"commit":commit,"paths":[path],**AUTHORITY}
    return scope,document,rail,retrieval


@pytest.mark.parametrize("stage",["index","retrieve"])
def test_rail_library_workspace_stale_mode_response(page,stage):
    scope,document,rail,retrieval = _rail_library_browser_receipts()
    held = []
    delayed = "library-rail-"+stage
    def respond(route):
        endpoint = route.request.url.rsplit("/",1)[-1]
        if endpoint == delayed:
            held.append(route)
        else:
            route.fulfill(json={"library-scope":scope,"library-index":document,"library-rail-index":rail}[endpoint])
    page.route("**/api/library-*",respond)
    page.locator("#library-open").click()
    page.get_by_label("A.md",exact=True).check()
    mode = page.locator("#library-mode")
    mode.select_option("compartments")
    output = page.locator("#library-index-output")
    if stage == "retrieve":
        page.locator("#library-index-run").click()
        output.wait_for(state="visible")
        page.locator("#library-query").fill("quantum")
    with page.expect_request("**/api/"+delayed):
        page.locator("#library-"+("index" if stage == "index" else "retrieve")+"-run").click()
    mode.select_option("documents")
    page.locator("#library-index-run").click()
    output.wait_for(state="visible")
    assert json.loads(output.text_content()) == document
    assert len(held) == 1
    with page.expect_response("**/api/"+delayed) as response:
        held[0].fulfill(json=rail if stage == "index" else retrieval)
    response.value.finished()
    page.evaluate("() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
    assert json.loads(output.text_content()) == document
    assert page.locator("#library-retrieval-output").is_hidden()


@pytest.mark.parametrize("alteration",["index_authority","retrieval_authority","receipt_binding","frame_binding"])
def test_rail_library_workspace_rejects_alteration(page,alteration):
    scope,document,rail,retrieval = _rail_library_browser_receipts()
    if alteration == "index_authority":
        rail["rail_index"]["write_authority"] = "GRANTED"
    elif alteration == "retrieval_authority":
        retrieval["retrieval"]["execution_authority"] = "GRANTED"
    elif alteration == "receipt_binding":
        retrieval["rail_library_sha256"] = "0"*64
    else:
        retrieval["retrieval"]["matches"][0]["frame"]["raw_sha256"] = "0"*64
    page.route("**/api/library-scope",lambda route:route.fulfill(json=scope))
    page.route("**/api/library-rail-index",lambda route:route.fulfill(json=rail))
    page.route("**/api/library-rail-retrieve",lambda route:route.fulfill(json=retrieval))
    page.locator("#library-open").click()
    page.get_by_label("A.md",exact=True).check()
    page.locator("#library-mode").select_option("compartments")
    page.locator("#library-index-run").click()
    output = page.locator("#library-index-output")
    if alteration == "index_authority":
        page.wait_for_function("() => document.getElementById(\"library-status\").textContent.includes(\"Examination failed\")")
        assert output.is_hidden()
        assert page.locator("#library-retrieve-run").is_disabled()
    else:
        output.wait_for(state="visible")
        page.locator("#library-query").fill("quantum")
        page.locator("#library-retrieve-run").click()
        page.wait_for_function("() => document.getElementById(\"library-status\").textContent.includes(\"Retrieval failed\")")
        assert output.is_visible()
        assert page.locator("#library-retrieval-output").is_hidden()
