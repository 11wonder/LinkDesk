"""LinkDesk signaling service. One process behind an HTTPS reverse proxy."""
import argparse
import asyncio
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from aiohttp import web, WSMsgType
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

BASE = Path(__file__).resolve().parent


def registry(path):
    db = sqlite3.connect(path)
    db.execute(
        "CREATE TABLE IF NOT EXISTS hosts(id TEXT PRIMARY KEY, public TEXT UNIQUE NOT NULL)"
    )
    return db


def ice_servers(server, secret):
    if not server:
        return []
    servers = [dict(urls="stun:" + server)]
    if secret:
        user = str(int(time.time()) + 1800) + ":" + secrets.token_hex(10)
        # coturn TURN REST API time-limited credentials
        mac = hmac.digest(secret.encode(), user.encode(), "sha1")
        servers.append(
            dict(
                urls="turn:" + server + "?transport=udp",
                username=user,
                credential=base64.b64encode(mac).decode(),
            )
        )
    return servers


async def receive(ws, seconds):
    obj = await ws.receive_json(timeout=seconds)
    if not isinstance(obj, dict):
        raise ValueError()
    return obj


def application(db, origin, turn="", secret=""):
    hosts = {}
    pending = {}
    app = web.Application(client_max_size=65536)

    async def home(request):
        text = (BASE / "viewer.html").read_text("utf8")
        text = (
            text.replace("IS_KNOWN", "false")
            .replace("DEVICE_ID", "")
            .replace("<!-- WAN -->", '<script src="/wan.js"></script>')
        )
        return web.Response(
            text=text,
            content_type="text/html",
            headers={
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'self' 'unsafe-inline'; img-src 'self' blob:; connect-src 'self' "
                + origin.replace("https:", "wss:")
                + "; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            },
        )

    async def serve_host(ws):
        nonce = secrets.token_hex(32)
        await ws.send_json(dict(challenge=nonce))
        msg = await receive(ws, 10)
        code = str(msg["id"])
        row = db.execute("SELECT public FROM hosts WHERE id=?", (code,)).fetchone()
        if not row or code in hosts:
            await ws.send_json(dict(error="本机尚未获准接入或已在线，请核对登记码。"))
            return
        invite = str(msg["digest"])
        if not re.fullmatch("[a-f0-9]{64}", invite):
            return
        public = Ed25519PublicKey.from_public_bytes(bytes.fromhex(row[0]))
        public.verify(
            bytes.fromhex(msg["proof"]),
            f"LinkDesk register {nonce} {code} {invite}".encode(),
        )
        hosts[code] = (ws, invite)
        try:
            await ws.send_json(dict(online=True))
            async for packet in ws:
                if packet.type != WSMsgType.TEXT:
                    break
                reply = packet.json()
                slot = pending.get(code)
                if slot and slot[0] == reply["sid"] and not slot[1].done():
                    slot[1].set_result(reply)
        finally:
            hosts.pop(code, None)
            if code in pending and not pending[code][1].done():
                pending[code][1].set_result(dict(error="设备已离线"))

    async def serve_viewer(ws):
        msg = await receive(ws, 8)
        code = str(msg["id"])
        pair = hosts.get(code)
        digest = hashlib.sha256(str(msg["invite"]).encode()).hexdigest()
        if not pair or not secrets.compare_digest(pair[1], digest):
            await ws.send_json(dict(error="设备未共享或邀请已失效"))
            return
        if code in pending:
            await ws.send_json(dict(error="另一台设备正在连接，请稍后再试"))
            return
        sid = secrets.token_hex(16)
        result = asyncio.get_running_loop().create_future()
        pending[code] = (sid, result)
        try:
            await ws.send_json(dict(ice=ice_servers(turn, secret)))
            offer = (await receive(ws, 18))["offer"]
            if not isinstance(offer, str) or len(offer) > 48000:
                raise ValueError()
            await pair[0].send_json(
                dict(offer=offer, sid=sid, ice=ice_servers(turn, secret))
            )
            await ws.send_json(await asyncio.wait_for(result, 18))
        finally:
            pending.pop(code, None)

    async def socket(request):
        viewer = request.path == "/join"
        if viewer and request.headers.get("Origin") != origin:
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(max_msg_size=65536, heartbeat=20, compress=False)
        await ws.prepare(request)
        try:
            await (serve_viewer(ws) if viewer else serve_host(ws))
        except (
            TimeoutError,
            ValueError,
            KeyError,
            TypeError,
            ConnectionError,
            InvalidSignature,
        ):
            if not ws.closed:
                await ws.send_json(dict(error="连接协商失败，请检查设备授权和网络"))
        finally:
            await ws.close()
        return ws

    app.router.add_get("/", home)
    for url, file in [
        ("/devices.png", "assets/devices.png"),
        ("/logo.png", "assets/logo.png"),
        ("/wan.js", "wan.js"),
    ]:

        async def asset(request, file=file):
            return web.FileResponse(BASE / file)

        app.router.add_get(url, asset)
    app.router.add_get("/host", socket)
    app.router.add_get("/join", socket)

    async def shutdown(app):
        await asyncio.gather(*(ws.close() for ws, _ in list(hosts.values())))

    app.on_shutdown.append(shutdown)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["allow", "remove", "serve"])
    parser.add_argument("device", nargs="?", default="")
    args = parser.parse_args()
    db = registry(os.environ.get("LINKDESK_DB", "devices.sqlite"))
    if args.command == "allow":
        if not re.fullmatch("[0-9]{9}:[a-f0-9]{64}", args.device):
            parser.error("请输入完整的电脑登记码")
        with db:
            db.execute("INSERT INTO hosts VALUES (?,?)", args.device.split(":"))
    elif args.command == "remove":
        with db:
            db.execute("DELETE FROM hosts WHERE id=?", (args.device,))
        print("如需立即断开已有会话，请停止电脑端共享或重启协调服务。")
    else:
        origin = os.environ["LINKDESK_ORIGIN"]
        if not re.fullmatch(r"https://[A-Za-z0-9.-]+(:[0-9]+)?", origin):
            parser.error("无效的站点地址")
        web.run_app(
            application(
                db,
                origin,
                os.getenv("LINKDESK_TURN", ""),
                os.getenv("LINKDESK_TURN_SECRET", ""),
            ),
            host="127.0.0.1",
            port=18745,
            access_log=None,
        )
