"""Local-only control plane + Chrome, using synthetic content and optional test TURN."""
import asyncio
import os
from pathlib import Path
import secrets
import ssl
import tempfile
import threading
import aiohttp
from aiohttp import web
from devices import Device
from gateway import application, registry
from internet import identity, share
from server import Host, tls
from test_viewer import Mock, async_playwright, width


async def run(tmp, turn, secret):
    ip = "127.0.0.1"
    site = "https://127.0.0.1:18748"
    profile = Device(tmp)
    password = secrets.token_hex(14)
    profile.set_password(password)
    _, pub = identity(profile)
    db = registry(":memory:")
    db.execute("INSERT INTO hosts VALUES (?,?)", (profile.id, pub))
    runner = web.AppRunner(application(db, site, turn, secret), access_log=None)
    await runner.setup()
    ctx, _ = tls(ip, tmp)
    await web.TCPSite(runner, ip, 18748, ssl_context=ctx).start()
    trust = ssl.create_default_context(cafile=str(tmp / "tls-127.0.0.1.pem"))
    ready = asyncio.Event()
    stop = threading.Event()
    events = []

    def notify(k, v):
        if k == "ready":
            ready.set()
        if k == "peer":
            events.append(v)

    host = Host(ip, False, notify, Mock, profile=profile)
    task = asyncio.create_task(share(host, stop, site, trust))
    try:
        await asyncio.wait_for(ready.wait(), 6)
        async with aiohttp.ClientSession() as client:
            async with client.ws_connect(site + "/join", origin=site, ssl=trust) as ws:
                await ws.send_json({"id": profile.id, "invite": "wrong"})
                assert "error" in await ws.receive_json()
            async with client.ws_connect(site + "/host", ssl=trust) as ws:
                await ws.receive_json()
                await ws.send_json({"id": profile.id})
                assert "error" in await ws.receive_json()
        async with async_playwright() as p:
            browser = await p.chromium.launch(channel="chrome", headless=True)
            page = await browser.new_page(
                ignore_https_errors=True,
                viewport={"width": 390, "height": 820},
                has_touch=True,
            )
            page.set_default_timeout(22000)
            page.on("pageerror", lambda e: print("JS", e))
            if turn:
                await page.add_init_script(
                    """const Native=window.RTCPeerConnection;window.RTCPeerConnection=class extends Native{constructor(c){super({...c,iceTransportPolicy:'relay'})}}"""
                )
            await page.goto(host.url)
            await page.fill("#pin", password)
            await page.check("#remember")
            await page.click("#join")
            try:
                await page.wait_for_selector("#stage:not([hidden])")
                await width(page, 960)
                await page.tap("#screen")
                await asyncio.sleep(0.5)
                print("route", await page.inner_text("#status"), flush=True)
                assert ("中继" if turn else "直连") in await page.inner_text("#status")
                await page.click("#bye")
                await page.wait_for_selector("#login")
                await asyncio.sleep(0.6)
                assert events[-1] is None
                assert [x["op"] for x in Mock.messages][:2] == ["down", "up"]
                await page.goto(site)
                await page.get_by_text("常用电脑", exact=False).click()
                await page.wait_for_selector("#stage:not([hidden])")
                await width(page, 960)
                stop.set()
                await page.wait_for_selector("#login")
                print("OK: sign-in, consent, JPEG, input, reconnect, stop", flush=True)
            finally:
                print(
                    "UI:", await page.inner_text("#err"), "events", events, flush=True
                )
                await browser.close()
    finally:
        stop.set()
        await task
        await runner.cleanup()
        db.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(
            run(Path(tmp), os.getenv("TEST_TURN", ""), os.getenv("TEST_SECRET", ""))
        )
