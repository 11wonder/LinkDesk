import asyncio
import collections
import datetime
import ipaddress
import json
import secrets
import ssl
import tempfile
import re
from devices import Discovery, DISCOVERY_PORT, save
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from aiohttp import web, WSMsgType
from desktop import Desktop, MAC


def tls(ip, folder=None):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    pem = folder / ("tls-" + ip + ".pem") if folder else None
    if pem and pem.exists():
        cert = x509.load_pem_x509_certificate(pem.read_bytes())
        if cert.not_valid_after_utc > datetime.datetime.now(
            datetime.timezone.utc
        ) + datetime.timedelta(days=1):
            ctx.load_cert_chain(pem)
            return ctx, cert.fingerprint(hashes.SHA256()).hex().upper()
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "LinkDesk")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(ip))]),
            False,
        )
        .sign(key, hashes.SHA256())
    )
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "key.pem"
        path.write_bytes(
            cert.public_bytes(serialization.Encoding.PEM)
            + key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        ctx.load_cert_chain(path)
        if pem:
            save(pem, path.read_bytes())
    return ctx, cert.fingerprint(hashes.SHA256()).hex().upper()


class Host:
    def __init__(self, ip, vpn, notify, device=Desktop, port=8742, profile=None):
        self.profile = profile
        self.auth_lock = asyncio.Lock()
        self.ip, self.vpn, self.notify, self.device, self.port = (
            ip,
            vpn,
            notify,
            device,
            port,
        )
        self.url = f"{'http' if vpn and not profile else 'https'}://{ip}:{port}"
        self.pin = f"{secrets.randbelow(10**10):010d}"
        self.active = None
        self.failures = collections.deque(maxlen=10)
        self.html = Path(__file__).with_name("viewer.html").read_text(encoding="utf8")

    async def index(self, request):
        token = request.cookies.get("__Host-LinkDesk", "")
        known = self.profile and self.profile.trusted(token)
        html = self.html.replace(
            "DEVICE_ID", self.profile.id if self.profile else ""
        ).replace("IS_KNOWN", "true" if known else "false")
        response = web.Response(
            text=html,
            content_type="text/html",
            headers={
                "Cache-Control": "no-store",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self' blob:; connect-src 'self' "
                + self.url.replace("http", "ws", 1)
                + "; frame-ancestors 'none'",
            },
        )

        if self.profile and not known:
            response.set_cookie(
                "__Host-LinkDesk",
                secrets.token_hex(32),
                secure=True,
                httponly=True,
                samesite="Strict",
                max_age=2592000,
                path="/",
            )
        return response

    async def authenticate(self, raw, request):
        if self.profile and self.profile.fixed and not raw.startswith("{"):
            return False, None
        if not self.profile or not raw.startswith("{"):
            return secrets.compare_digest(raw.encode(), self.pin.encode()), None
        try:
            msg = json.loads(raw)
        except ValueError:
            return False, None
        if msg.get("id") != self.profile.id:
            return False, None
        secret = msg.get("secret", "")
        if not isinstance(secret, str):
            return False, None
        cookie = request.cookies.get("__Host-LinkDesk", "")
        if msg.get("quick"):
            return self.profile.trusted(secret or cookie), None
        if not self.profile.fixed and secrets.compare_digest(
            secret.encode(), self.pin.encode()
        ):
            return True, None
        if not await asyncio.to_thread(self.profile.matches, secret):
            return False, None
        if not msg.get("remember") or self.active:
            return True, None
        browser = msg.get("browser") is True
        token = cookie if browser else secrets.token_hex(32)
        if re.fullmatch("[0-9a-f]{64}", token):
            self.profile.remember(token)
            return True, True if browser else token
        return True, None

    async def session(self, request):
        if (
            self.vpn
            and self.ip != "127.0.0.1"
            and ipaddress.ip_address(request.remote)
            not in ipaddress.ip_network("100.64.0.0/10")
        ):
            raise web.HTTPForbidden()
        if request.headers.get("Origin") != self.url:
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(max_msg_size=8192, heartbeat=12, compress=False)
        await ws.prepare(request)
        return await self.exchange(ws, request)

    async def exchange(self, ws, request):
        try:
            pin = await ws.receive_str(timeout=8)
        except (TimeoutError, TypeError):
            await ws.close()
            return ws
        error = None
        async with self.auth_lock:
            if self.stop.is_set() or ws.closed:
                await ws.close()
                return ws
            if len(self.failures) == 10 and time.monotonic() - self.failures[0] < 60:
                error = "尝试过多，请一分钟后再试"
            else:
                ok, remembered = await self.authenticate(pin, request)
                if not ok:
                    self.failures.append(time.monotonic())
                    error = (
                        "配对码不正确，请重新输入" if not self.profile else "设备 ID、密码或配对码不正确，请重新输入"
                    )
                elif self.active:
                    error = "已有设备在控制，请先断开"
                elif not self.stop.is_set():
                    self.active = ws
        if error:
            await ws.send_json({"error": error})
        elif self.active is ws:
            try:
                self.notify("peer", request.remote)
                await ws.send_json(
                    {
                        "os": "Mac" if MAC else "Windows",
                        "remembered": remembered,
                        "id": self.profile.id if self.profile else "",
                    }
                )
                await self.control(ws)
            except (ConnectionError, TimeoutError):
                pass
            except Exception as e:
                self.notify("error", str(e))
                if not ws.closed:
                    await ws.send_json({"error": "桌面不可用，请检查主机权限并重启共享"})
            finally:
                self.active = None
                self.notify("peer", None)
        await ws.close()
        return ws

    async def control(self, ws):
        loop = asyncio.get_running_loop()
        ready = asyncio.Event()
        width = 1440
        with ThreadPoolExecutor(max_workers=1) as pool:
            desk = await loop.run_in_executor(pool, self.device)

            async def frames():
                while not ws.closed:
                    await asyncio.wait_for(ready.wait(), 30)
                    ready.clear()
                    start = loop.time()
                    data = await loop.run_in_executor(pool, desk.frame, width)
                    await ws.send_bytes(data)
                    await asyncio.sleep(max(0, 0.08 - loop.time() + start))

            async def commands():
                nonlocal width
                async for packet in ws:
                    if packet.type != WSMsgType.TEXT:
                        break
                    msg = json.loads(packet.data)
                    if msg["op"] == "frame":
                        width = 960 if msg.get("low") else 1600
                        ready.set()
                    else:
                        await loop.run_in_executor(pool, desk.handle, msg)

            tasks = [asyncio.create_task(fn()) for fn in (frames, commands)]
            try:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                await loop.run_in_executor(pool, desk.close)

    async def run(self, stop):
        self.stop = stop
        app = web.Application()
        app.add_routes([web.get("/", self.index), web.get("/session", self.session)])
        for name in ("devices.png", "logo.png"):

            async def asset(request, name=name):
                return web.FileResponse(Path(__file__).with_name("assets") / name)

            app.router.add_get("/" + name, asset)
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=2)
        await runner.setup()
        discovery = None
        try:
            ctx, fp = (
                (None, None)
                if self.vpn and not self.profile
                else tls(self.ip, self.profile.folder if self.profile else None)
            )
            await web.TCPSite(runner, self.ip, self.port, ssl_context=ctx).start()
            if self.profile and not self.vpn and self.ip != "127.0.0.1":
                try:
                    (
                        discovery,
                        _,
                    ) = await asyncio.get_running_loop().create_datagram_endpoint(
                        lambda: Discovery(self.profile.id, fp),
                        local_addr=("0.0.0.0", DISCOVERY_PORT),
                    )
                except OSError:
                    self.notify("discovery_failed", None)
            self.notify("ready", fp)
            while not stop.is_set():
                await asyncio.sleep(0.1)
        finally:
            if discovery:
                discovery.close()
            if self.active:
                await self.active.close()
            await runner.cleanup()
