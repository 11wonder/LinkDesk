"""Run with Playwright and Chrome. Uses only a generated test screen on loopback."""
import asyncio
import io
import threading
import aiohttp
from PIL import Image
from playwright.async_api import async_playwright
from server import Host


class Mock:
    messages = []
    def frame(self,width):
        buf = io.BytesIO()
        Image.new('RGB',(width,width//2),'navy').save(buf,'JPEG')
        return buf.getvalue()
    def handle(self,msg):
        self.messages.append(msg)
    def close(self):
        self.messages.append({'op':'closed'})


async def width(page,n):
    for _ in range(50):
        if await page.locator("#screen").evaluate("el=>el.naturalWidth")==n:
            return
        await asyncio.sleep(.05)
    raise AssertionError(n)

async def test(vpn):
    stop = threading.Event()
    ready = asyncio.Event()
    def notify(k,v):
        if k=='ready':
            ready.set()
        if k=='error':
            print('ERROR',v)
    host = Host('127.0.0.1',vpn,notify,Mock,18742)
    task = asyncio.create_task(host.run(stop))
    try:
        await asyncio.wait_for(ready.wait(),4)
        async with async_playwright() as p:
            browser = await p.chromium.launch(channel='chrome',headless=True)
            page = await browser.new_page(ignore_https_errors=True,viewport={'width':390,'height':820},has_touch=True)
            page.set_default_timeout(4000)
            page.on('pageerror',lambda e:print(e))
            page.on('console',lambda msg:print(msg.text) if msg.type=='error' else None)
            await page.goto(host.url)
            assert await page.evaluate('document.body.scrollWidth<=390')
            assert await page.evaluate('Array.from(document.images).filter(i=>i.hasAttribute("src")).every(i=>i.naturalWidth>0)')
            await page.click('#help')
            await page.wait_for_selector('#guide[open]')
            await page.click('#closeHelp')
            await page.fill('#pin',str((int(host.pin)+1)%10**10).zfill(10))
            await page.click('#join')
            await page.wait_for_selector('text=配对码不正确，请重新输入')
            await page.fill('#pin',host.pin)
            await page.click('#join')
            await width(page,1600)
            async with aiohttp.ClientSession() as client:
                url=host.url+'/session'
                try:
                    await client.ws_connect(url,origin='https://example.org',ssl=False)
                    raise AssertionError('origin')
                except aiohttp.WSServerHandshakeError as e:
                    assert e.status==403
                async with client.ws_connect(url,origin=host.url,ssl=False) as conn:
                    await conn.send_str(host.pin)
                    assert '已有设备' in (await conn.receive_json())['error']
            await page.tap('#screen')
            await page.tap('#keyboard')
            await page.fill('#words','你好')
            await page.tap('#send')
            await page.tap('#hide')
            await page.click('#quality')
            await width(page,960)
            await page.set_viewport_size({'width':1366,'height':768})
            await page.click('#help')
            await page.keyboard.press('Escape')
            await page.wait_for_selector('#guide',state='hidden')
            await page.keyboard.press('Enter')
            await page.click('#bye')
            await page.wait_for_selector('#login')
            await asyncio.sleep(.2)
            print(vpn,Mock.messages)
            assert [m['op'] for m in Mock.messages]==['down','up','text','key','closed']
            assert Mock.messages[2]['text']=='你好'
            Mock.messages.clear()
            await page.fill('#pin',host.pin)
            await page.click('#join')
            await width(page,960)
            stop.set()
            await page.wait_for_selector('#login')
            await asyncio.wait_for(task,4)
            assert Mock.messages.pop()['op']=='closed'
            await browser.close()
    finally:
        stop.set()
        await task

if __name__=='__main__':
    for vpn in (False,True):
        asyncio.run(test(vpn))
