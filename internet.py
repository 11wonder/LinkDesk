"""Visible, operator-started Internet sharing over WebRTC data channels."""
import asyncio
import hashlib
import json
import re
import secrets
import ssl
from types import SimpleNamespace
import aiohttp
import certifi
from aiortc import (
    RTCPeerConnection,
    RTCSessionDescription,
    RTCConfiguration,
    RTCIceServer,
)
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from devices import save


def identity(profile):
    path = profile.folder / "identity.key"
    if not path.exists():
        save(path, Ed25519PrivateKey.generate().private_bytes_raw())
    key = Ed25519PrivateKey.from_private_bytes(path.read_bytes())
    return key, key.public_key().public_bytes_raw().hex()


def origin(value):
    value = value.strip().rstrip("/").lower()
    if "://" not in value:
        value = "https://" + value
    if not re.fullmatch(r"https://[a-z0-9.-]+(?::[0-9]{1,5})?", value):
        raise ValueError("请输入公司提供的 HTTPS 域名，不含路径。")
    return value


class Channel:
    """Bounded adapter for the existing screen and input handlers."""

    def __init__(self, ch):
        self.ch = ch
        self.queue = asyncio.Queue(maxsize=128)
        self.closed = False
        ch.on("close", self.finish)
        ch.on("message", self.message)

    def finish(self):
        if not self.closed:
            self.closed = True
            while not self.queue.empty():
                self.queue.get_nowait()
            self.queue.put_nowait(None)

    def message(self, value):
        if self.closed:
            return
        if not isinstance(value, str) or len(value) > 8192 or self.queue.full():
            self.finish()
            self.ch.close()
        else:
            self.queue.put_nowait(value)

    async def receive_str(self, timeout):
        data = await asyncio.wait_for(self.queue.get(), timeout)
        if data is None:
            raise TypeError()
        return data

    def __aiter__(self):
        return self

    async def __anext__(self):
        msg = await self.queue.get()
        if msg is None:
            raise StopAsyncIteration
        return SimpleNamespace(type=aiohttp.WSMsgType.TEXT, data=msg)

    async def send_json(self, msg):
        if not self.closed:
            self.ch.send(json.dumps(msg))

    async def send_bytes(self, data):
        # Keep each SCTP message below 16 KiB; a zero-length packet ends the frame.
        for i in range(0, len(data), 16384):
            while self.ch.bufferedAmount > 262144 and not self.closed:
                await asyncio.sleep(0.01)
            if self.closed:
                return
            self.ch.send(data[i : i + 16384])
        self.ch.send(b"")

    async def close(self):
        self.finish()
        self.ch.close()


async def answer(host, signal, key, msg):
    sid = msg["sid"]
    ice = [RTCIceServer(**item) for item in msg["ice"]]
    pc = RTCPeerConnection(RTCConfiguration(iceServers=ice))
    channel = asyncio.get_running_loop().create_future()

    @pc.on("datachannel")
    def opened(ch):
        if ch.label != "linkdesk" or channel.done():
            ch.close()
        else:
            channel.set_result(Channel(ch))

    @pc.on("connectionstatechange")
    def changed():
        if (
            pc.connectionState in ("failed", "closed")
            and channel.done()
            and not channel.cancelled()
        ):
            channel.result().finish()

    try:
        offer = msg["offer"]
        if (
            len(offer) > 48000
            or len(re.findall("^m=", offer, re.M)) != 1
            or "m=application " not in offer
        ):
            raise ValueError("invalid offer")
        await pc.setRemoteDescription(RTCSessionDescription(sdp=offer, type="offer"))
        await pc.setLocalDescription(await pc.createAnswer())
        sdp = pc.localDescription.sdp
        proof = key.sign(("LinkDesk answer " + offer + "\n" + sdp).encode()).hex()
        await signal.send_json(dict(sid=sid, answer=sdp, proof=proof))
        ws = await asyncio.wait_for(channel, 25)
        await host.exchange(ws, SimpleNamespace(cookies={}, remote="外网设备"))
    except (TimeoutError, ConnectionError, ValueError, KeyError, TypeError):
        if not signal.closed:
            await signal.send_json(dict(sid=sid, error="未能建立直连或中继连接"))
    finally:
        if channel.done() and not channel.cancelled():
            channel.result().finish()
        await pc.close()


async def share(host, stop, site, context=None):
    if not host.profile.fixed:
        raise ValueError("请先设置固定密码。")
    host.stop = stop
    site = origin(site)
    key, pub = identity(host.profile)
    if "invite" not in host.profile.data:
        host.profile.data["invite"] = secrets.token_hex(16)
        host.profile.save()
    invite = host.profile.data["invite"]
    digest = hashlib.sha256(invite.encode()).hexdigest()
    code = host.profile.id
    host.url = site + "/#" + code + "." + invite + "." + pub
    ctx = context or ssl.create_default_context(cafile=certifi.where())

    async def serve():
        peer = None
        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=15)
        ) as session:
            async with session.ws_connect(
                site + "/host", ssl=ctx, heartbeat=20, compress=0, max_msg_size=65536
            ) as signal:
                nonce = (await signal.receive_json(timeout=8))["challenge"]
                signature = key.sign(
                    f"LinkDesk register {nonce} {code} {digest}".encode()
                ).hex()
                await signal.send_json(dict(id=code, digest=digest, proof=signature))
                ack = await signal.receive_json(timeout=8)
                if not ack.get("online"):
                    raise ValueError("未获授权或设备已在线，请核对公司地址和本机登记码。")
                host.notify("ready", pub.upper())
                try:
                    async for packet in signal:
                        if packet.type != aiohttp.WSMsgType.TEXT:
                            break
                        msg = packet.json()
                        if peer and not peer.done():
                            await signal.send_json(
                                dict(sid=msg["sid"], error="这台电脑正在连接或使用中")
                            )
                        else:
                            if peer:
                                await asyncio.gather(peer, return_exceptions=True)
                            peer = asyncio.create_task(answer(host, signal, key, msg))
                finally:
                    if peer:
                        peer.cancel()
                        await asyncio.gather(peer, return_exceptions=True)
        if not stop.is_set():
            raise ConnectionError("外网连接已中断，请重新开始共享。")

    task = asyncio.create_task(serve())
    try:
        while not stop.is_set() and not task.done():
            await asyncio.sleep(0.1)
        if task.done():
            await task
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
