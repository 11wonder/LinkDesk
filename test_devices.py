"""End-to-end local profile tests. No real desktop or LAN is involved."""
import asyncio
from contextlib import asynccontextmanager
import secrets
import tempfile
import threading
from unittest.mock import Mock as Spy
import aiohttp
from devices import Device, Discovery
from server import Host
from test_viewer import Mock, async_playwright, width


@asynccontextmanager
async def running(directory):
    ready = asyncio.Event()
    stop = threading.Event()

    def notify(kind, value):
        if kind == "ready":
            host.fp = value
            ready.set()
        if kind == "error":
            raise AssertionError(value)

    host = Host("127.0.0.1", False, notify, Mock, 18743, Device(directory))
    task = asyncio.create_task(host.run(stop))
    try:
        await asyncio.wait_for(ready.wait(), 5)
        yield host
    finally:
        stop.set()
        await asyncio.wait_for(task, 5)


async def login(host, value, quick=False, device=None):
    async with aiohttp.ClientSession() as client:
        async with client.ws_connect(
            host.url + "/session", origin=host.url, ssl=False
        ) as ws:
            await ws.send_json(
                dict(
                    id=device or host.profile.id,
                    secret=value,
                    remember=True,
                    quick=quick,
                )
            )
            return await ws.receive_json()


async def test(directory):
    profile = Device(directory)
    password = secrets.token_urlsafe(18)
    profile.set_password(password)
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome")
        page = await browser.new_page(ignore_https_errors=True)
        page.set_default_timeout(5000)
        async with running(directory) as host:
            fp = host.fp
            assert host.profile.id == profile.id
            discovery = Discovery(profile.id, fp)
            transport = Spy()
            discovery.connection_made(transport)
            discovery.datagram_received(discovery.query, ("203.0.113.1", 50000))
            discovery.datagram_received(b"bad", ("192.168.1.20", 50000))
            transport.sendto.assert_not_called()
            discovery.datagram_received(discovery.query, ("192.168.1.20", 50000))
            transport.sendto.assert_called_once_with(
                discovery.query + b" " + fp.encode(), ("192.168.1.20", 50000)
            )
            assert "error" in await login(host, host.pin)
            assert "error" in await login(host, password, device="000000000")
            assert "error" in await login(host, password + "x")
            mobile = (await login(host, password))["remembered"]
            assert (
                len(mobile) == 64
                and mobile not in profile.file.read_text()
                and password not in profile.file.read_text()
            )
            await page.goto(host.url)
            await page.fill("#pin", password)
            await page.check("#remember")
            await page.click("#join")
            await width(page, 1600)
            await page.click("#bye")
            await page.wait_for_selector("#login")
        async with running(directory) as host:
            assert host.fp == fp and host.profile.id == profile.id
            assert "os" in await login(host, mobile, True)
            await page.reload()
            assert await page.inner_text("#join") == "一键连接"
            await page.click("#join")
            await width(page, 1600)
            await page.click("#bye")
            await page.wait_for_selector("#login")
        Device(directory).set_password(secrets.token_urlsafe(18))
        async with running(directory) as host:
            assert "error" in await login(host, mobile, True)
            assert "error" in await login(host, password)
            await page.reload()
            assert await page.is_visible("#pin")
        Device(directory).set_password(None)
        async with running(directory) as host:
            assert (await login(host, host.pin))["remembered"] is None
        await browser.close()
    print(
        "OK: discovery, password, trusted browser + mobile, restart, revocation, temporary access"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(test(tmp))
