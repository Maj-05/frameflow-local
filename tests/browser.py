"""Run from repository root with Pillow, Playwright and Chromium installed."""
import zlib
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
    assert not page.is_checked('#circle')
    for w,h in [(15,15),(22,15),(15,22)]:
        inputs,expected = [],[]
        for i,color in enumerate([(255,0,0,255),(0,255,0,128)]):
            original = Image.new('RGBA',(w,h),color)
            buf = io.BytesIO()
            original.save(buf,'PNG')
            inputs.append(dict(name=f'{i}.png',mimeType='image/png',buffer=buf.getvalue()))
            ref = Image.new('RGBA',(w,h))
            for y in range(h):
                for x in range(w):
                    hits = sum((x+(a+.5)/8-w/2)**2+(y+(b+.5)/8-h/2)**2 <= (min(w,h)/2)**2
                               for a in range(8) for b in range(8))
                    alpha = int(color[3]*hits/64+.5)
                    if alpha:
                        ref.putpixel((x,y),(*color[:3],alpha))
            assert ref.getpixel((0,0))[3] == 0 and ref.getpixel((w//2,h//2)) == color
            assert any(0 < a < color[3] for a in ref.getchannel('A').tobytes())
            expected.append(ref.tobytes())
        choose(inputs)
        page.fill('#delay','179')
        page.press('#delay','Tab')
        page.press('#circle','Space')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        for i in range(2):
            if i:
                click('next')
            for canvas in ['#screen','.active canvas']:
                pixels = page.locator(canvas).evaluate(
                    "c=>Array.from(c.getContext('2d').getImageData(0,0,c.width,c.height).data)")
                assert bytes(pixels) == expected[i]
            with Image.open(download('single')) as single:
                assert single.size == (w,h) and single.tobytes() == expected[i]
        path = download('animation')
        raw = path.read_bytes()
        pos = 8
        while pos < len(raw):
            end = pos+8+int.from_bytes(raw[pos:pos+4],'big')
            assert zlib.crc32(raw[pos+4:end]) == int.from_bytes(raw[end:end+4],'big')
            pos = end+4
        assert pos == len(raw)
        with Image.open(path) as anim:
            assert anim.size == (w,h) and anim.n_frames == 2 and anim.info['loop'] == 1
            for i in range(2):
                anim.seek(i)
                assert anim.info['duration'] == [179,100][i]
                assert anim.tobytes() == expected[i]
        archive = download('batch')
        assert f'· {archive.stat().st_size} 字节' in page.inner_text('#status')
        assert str(archive.stat().st_size) in page.inner_text('#zipSize')
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None and len(z.namelist()) == 2
            for i,name in enumerate(z.namelist()):
                with Image.open(io.BytesIO(z.read(name))) as image:
                    assert image.size == (w,h) and image.tobytes() == expected[i]
        click('circle')
        with Image.open(download('single')) as restored:
            assert restored.tobytes() == original.tobytes()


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
