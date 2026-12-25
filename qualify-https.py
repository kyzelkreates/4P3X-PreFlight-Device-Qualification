# 4P3X PreFlight™ | 4P3X AI™ | Kyzel Kreates™ | MIT
"""Verify the exact candidate served over HTTPS and restarted offline in Chromium."""
import hashlib
import json
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urljoin
from urllib.request import Request, urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent
URL = 'https://kyzelkreates.github.io/4P3X-PreFlight-Device-Qualification/'
EXPECTED_FILES = {'LICENSE', 'icon-192.png', 'icon-512.png', 'index.html', 'manifest.json', 'sw.js'}
OUTCOMES = [('broken', 'REVIEW'), ('private', 'REVIEW'), ('manifest', 'REVIEW'), ('fixed', 'PASS')]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify_files():
    expected = dict((name, value) for value, name in (line.split() for line in (ROOT / 'SHA256SUMS').read_text().splitlines()))
    assert set(expected) == EXPECTED_FILES, 'Unexpected checksum manifest'
    for name, value in expected.items():
        assert digest((ROOT / name).read_bytes()) == value, f'Local digest mismatch: {name}'
    for _ in range(18):
        try:
            for name, value in expected.items():
                target = urljoin(URL, name)
                with urlopen(Request(target, headers={'Accept-Encoding': 'identity', 'Cache-Control': 'no-cache'}), timeout=15) as res:
                    assert res.geturl() == target and res.status == 200, f'Unexpected URL: {name}'
                    assert digest(res.read(2_000_000)) == value, f'Hosted digest mismatch: {name}'
                    if name == 'sw.js':
                        assert 'javascript' in res.headers.get_content_type(), 'Wrong service worker content type'
            with urlopen(URL, timeout=15) as res:
                assert res.geturl() == URL and digest(res.read(2_000_000)) == expected['index.html']
            print('PASS all six live HTTPS files match original checksums; root and service worker MIME verified', flush=True)
            return
        except (OSError, AssertionError) as err:
            last = err
            time.sleep(5)
    raise RuntimeError('Exact Pages candidate unavailable') from last


def run_samples(page):
    page.locator('#overview [data-view="Community"]').click()
    for sample, verdict in OUTCOMES:
        page.locator('#communitySample').select_option(sample)
        page.locator('#communityPrediction').select_option(verdict)
        page.locator('#communityRun').click()
        expect(page.locator('#communityVerdict')).to_have_text(verdict, timeout=15000)
        expect(page.locator('#communityPredictionResult')).to_contain_text('matched')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    expect(page.locator('#communityProgressText')).to_have_text('4 of 4 samples checked this session')
    with page.expect_download() as download:
        page.locator('#communitySave').click()
    receipt = json.loads(download.value.path().read_text())
    assert receipt['sample'] == 'fixed' and receipt['verdict'] == 'PASS'
    print('PASS four actual bundled ZIP reviews and local receipt (3 REVIEW, 1 PASS)', flush=True)


def verify_browser():
    opts = dict(executable_path=os.getenv('CHROMIUM_PATH'), viewport={'width': 390, 'height': 667}, is_mobile=True, has_touch=True, device_scale_factor=2, accept_downloads=True)
    with TemporaryDirectory() as profile, sync_playwright() as pw:
        context = pw.chromium.launch_persistent_context(profile, **opts)
        page = context.pages[0]
        page.goto(URL, wait_until='load')
        expect(page.locator('header small')).to_have_text('7.5.0')
        # Poll using CDP evaluation rather than Playwright's eval-based
        # wait_for_function; the app deliberately disallows unsafe-eval.
        for _ in range(60):
            if page.evaluate('() => Boolean(navigator.serviceWorker.controller)'):
                break
            time.sleep(0.5)
        else:
            raise AssertionError('Service worker never controlled the page')
        assert page.evaluate('window.isSecureContext')
        assert page.evaluate('navigator.serviceWorker.controller.scriptURL') == urljoin(URL, 'sw.js')
        manifest = page.evaluate("async () => (await fetch(document.querySelector('link[rel=manifest]').href)).json()")
        assert manifest['start_url'] == './' and manifest['scope'] == './' and manifest['display'] == 'standalone'
        assert {x['sizes'] for x in manifest['icons']} >= {'192x192', '512x512'}
        cache_paths = page.evaluate('''async () => {
          const key = 'repocleaner-shell-' + new URL(location.href).pathname + '-v7.5.0-recovery';
          if (!(await caches.keys()).includes(key)) return [];
          return (await (await caches.open(key)).keys()).map(r => r.url).sort();
        }''')
        assert set(cache_paths) == {urljoin(URL, x) for x in ('./', 'index.html', 'manifest.json', 'icon-192.png', 'icon-512.png')}
        print('PASS secure context, controlling service worker, standalone manifest, icons and exact cache allowlist', flush=True)
        # Chromium reports its installability diagnostics separately from OS installation.
        cdp = context.new_cdp_session(page)
        info = cdp.send('Page.getAppManifest')
        assert not any(x.get('critical') for x in info.get('errors', [])), info.get('errors')
        diagnostics = cdp.send('Page.getInstallabilityErrors').get('installabilityErrors', [])
        if diagnostics:
            print(f'Chromium installability diagnostics: {diagnostics}', flush=True)
        else:
            print('PASS Chromium reports no installability errors; actual OS installation not tested', flush=True)
        context.close()
        context = pw.chromium.launch_persistent_context(profile, **opts)
        context.set_offline(True)
        page = context.pages[0]
        errors = []
        page.on('pageerror', lambda err: errors.append(str(err)))
        # Apply CDP offline emulation to the actual relaunched page too.
        # navigator.onLine alone is a hint; prove the navigation is served
        # by the worker and that an uncached network request cannot succeed.
        offline_cdp = context.new_cdp_session(page)
        offline_cdp.send('Network.enable')
        offline_cdp.send('Network.emulateNetworkConditions', {
            'offline': True, 'latency': 0,
            'downloadThroughput': 0, 'uploadThroughput': 0
        })
        navigation = page.goto(URL, wait_until='load')
        assert navigation and navigation.from_service_worker, 'Restart navigation did not come from service worker'
        expect(page.locator('#mode')).to_have_text('Local')
        expect(page.locator('header small')).to_have_text('7.5.0')
        blocked = page.evaluate('''async () => {
          try {
            await fetch('./manifest.json?offline-proof=' + Date.now(), {cache: 'no-store'});
            return false;
          } catch { return true; }
        }''')
        assert blocked, 'Uncached network request succeeded during offline restart'
        print(f'PASS uncached network request fails; navigator.onLine={page.evaluate("navigator.onLine")}', flush=True)
        run_samples(page)
        assert not errors, errors
        context.close()
        print('PASS full Chromium restart offline from persistent secure-origin service-worker cache', flush=True)
        assert not diagnostics, f'Chromium installability diagnostics: {diagnostics}'


if __name__ == '__main__':
    verify_files()
    verify_browser()
