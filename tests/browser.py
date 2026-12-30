"""Run from repository root with Pillow, Playwright and Chromium installed."""
import io
import shutil
import tempfile
import threading
import zipfile
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

from PIL import Image
from playwright.sync_api import sync_playwright, expect

def fixture(n, w=3):
    image = Image.new('RGBA', (w, 2))
    image.putpixel((n % w, 1), (n, 25, 20, 255))
    image.putpixel((0, 0), (255, 0, 0, 128))
    buf = io.BytesIO()
    image.save(buf, 'PNG')
    return dict(name=f'{n}.png', mimeType='image/png', buffer=buf.getvalue())

def verify(image, n):
    ref = Image.open(io.BytesIO(fixture(n)['buffer']))
    assert image.size == ref.size and image.convert('RGBA').tobytes() == ref.tobytes()

def exercise(page, root):
    def click(id):
        page.click('#'+id)
    def download(id):
        with page.expect_download() as info:
            click(id)
        target = root / info.value.suggested_filename
        info.value.save_as(target)
        return target
    def choose(files):
        with page.expect_file_chooser() as chooser:
            click('open')
        chooser.value.set_files(files)
        page.wait_for_selector('#desk:enabled')

    click('play')
    expect(page.locator("#position")).not_to_have_text("01 / 12")
    click('play')
    choose([fixture(10), fixture(2), fixture(3)])
    assert page.locator('.pick span').all_text_contents() == [f'{i}.png100 ms' for i in (2,3,10)]
    page.get_by_label('上移 第 3 帧').click()
    page.get_by_label('删除 第 3 帧').click()
    page.fill('#delay', '137')
    page.press('#delay','Tab')
    click('loop')
    click('prev')
    page.focus('#play')
    page.keyboard.press('Enter')
    expect(page.locator("#play")).to_have_text("播放")
    assert page.inner_text('#position') == '02 / 2'
    for bad in [[fixture(2),fixture(4,4)],[dict(fixture(1), buffer=b'bad')]]:
        choose(bad)
        assert '失败' in page.inner_text('#status')
        assert page.inner_text('#total') == '2 帧 · 237 ms'
    verify(Image.open(download('single')),10)
    with Image.open(download('animation')) as anim:
        assert anim.n_frames == 2 and anim.info['loop'] == 1
        for i,n in enumerate([2,10]):
            anim.seek(i)
            assert anim.info['duration'] == [100,137][i]
            verify(anim,n)
    with zipfile.ZipFile(download('batch')) as z:
        assert z.testzip() is None
        assert z.namelist() == ['frame-001.png','frame-002.png']
        for name,n in zip(z.namelist(), [2,10]):
            verify(Image.open(io.BytesIO(z.read(name))),n)

with ThreadingHTTPServer(('127.0.0.1',0),SimpleHTTPRequestHandler) as server, tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    threading.Thread(target=server.serve_forever,daemon=True).start()
    browser = pw.chromium.launch(executable_path=shutil.which('chromium'))
    for width in (320,390,1440):
        ctx = browser.new_context(viewport=dict(width=width,height=820))
        page = ctx.new_page()
        errors = []
        page.on('pageerror',lambda err: errors.append(str(err)))
        page.goto(f'http://127.0.0.1:{server.server_port}/')
        ctx.set_offline(True)
        requests = []
        page.on('request', lambda req: requests.append(req.url))
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        exercise(page, Path(folder))
        assert not requests and not errors, (requests,errors)
        ctx.close()
        print(width, 'passed')
    browser.close()
    server.shutdown()
