"""Ten separate test profiles, one gateway, ten simultaneous browser sessions."""
import asyncio
import secrets
from pathlib import Path
import ssl
import tempfile
import threading

from aiohttp import web
from devices import Device
from gateway import application, registry
from internet import identity, share
from server import Host, tls
from test_viewer import Mock, async_playwright, width


async def exercise(tmp):
    site = "https://127.0.0.1:18749"
    db = registry(":memory:")
    runner = web.AppRunner(application(db, site), access_log=None)
    await runner.setup()
    ctx, _ = tls("127.0.0.1", tmp)
    await web.TCPSite(runner, "127.0.0.1", 18749, ssl_context=ctx).start()
    trust = ssl.create_default_context(cafile=str(tmp / "tls-127.0.0.1.pem"))
    stop = threading.Event()
    tasks = []
    peers = set()
    samples = []
    try:
        for i in range(10):
            profile = Device(tmp / str(i))
            password = secrets.token_urlsafe(18)
            profile.set_password(password)
            _, pub = identity(profile)
            db.execute("INSERT INTO hosts VALUES (?,?)", (profile.id, pub))
            ready = asyncio.Event()

            def notify(kind, value, key=profile.id, started=ready):
                if kind == "ready":
                    started.set()
                if kind == "peer":
                    if value:
                        peers.add(key)
                    else:
                        peers.discard(key)

            host = Host("127.0.0.1", False, notify, Mock, profile=profile)
            tasks.append(asyncio.create_task(share(host, stop, site, trust)))
            await asyncio.wait_for(ready.wait(), 5)
            samples.append((host.url, password))
        async with async_playwright() as p:
            browser = await p.chromium.launch(channel="chrome", headless=True)
            context = await browser.new_context(
                ignore_https_errors=True, viewport={"width": 390, "height": 720}
            )

            async def connect(sample):
                url, password = sample
                page = await context.new_page()
                await page.goto(url)
                await page.fill("#pin", password)
                await page.click("#join")
                await page.wait_for_selector("#stage:not([hidden])", timeout=45000)
                await width(page, 960)
                return page

            pages = await asyncio.gather(*(connect(s) for s in samples))
            await asyncio.sleep(2)
            assert len(peers) == 10
            print("10 distinct simultaneous sessions with desktop frames", flush=True)
            stop.set()
            await asyncio.gather(*(page.wait_for_selector("#login") for page in pages))
            await browser.close()
    finally:
        stop.set()
        await asyncio.gather(*tasks)
        await runner.cleanup()
        db.close()
    assert not peers
    print("all 10 disconnected")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        asyncio.run(exercise(Path(directory)))
