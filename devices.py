"""Local device identity, access settings and on-demand discovery."""
import asyncio
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import sys
import tempfile
import time

from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

DISCOVERY_PORT = 8743
PREFIX = b"LinkDesk/1 "
LAN = tuple(
    map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
)


def storage():
    base = (
        Path.home() / "Library" / "Application Support"
        if sys.platform == "darwin"
        else Path(os.environ["LOCALAPPDATA"])
    )
    return base / "LinkDesk"


def save(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def derive(password, salt):
    return (
        Scrypt(salt=bytes.fromhex(salt), length=32, n=2**15, r=8, p=3)
        .derive(password.encode())
        .hex()
    )


class Device:
    def __init__(self, folder=None):
        self.folder = Path(folder) if folder else storage()
        self.file = self.folder / "device.json"
        if self.file.exists():
            self.data = json.loads(self.file.read_text("utf8"))
        else:
            self.data = {
                "id": str(100000000 + secrets.randbelow(900000000)),
                "trusted": [],
            }
            self.save()
        self.id = self.data["id"]

    def save(self):
        save(self.file, json.dumps(self.data).encode())

    @property
    def fixed(self):
        return bool(self.data.get("password"))

    def set_password(self, password):
        if password is not None and (
            not 12 <= len(password) <= 128 or password.isspace()
        ):
            raise ValueError("密码需要 12 至 128 个字符。")
        self.data.pop("invite",None)
        salt = secrets.token_hex(16)
        self.data.update(
            salt=salt, password=derive(password, salt) if password else None, trusted=[]
        )
        self.save()

    def matches(self, password):
        return (
            self.fixed
            and 12 <= len(password) <= 128
            and secrets.compare_digest(
                derive(password, self.data["salt"]), self.data["password"]
            )
        )

    def trusted(self, token):
        if not self.fixed or not re.fullmatch("[a-f0-9]{64}", token):
            return False
        digest = hashlib.sha256(token.encode()).hexdigest()
        return any(
            expiry > time.time() and secrets.compare_digest(digest, key)
            for key, expiry in self.data["trusted"]
        )

    def remember(self, token):
        digest = hashlib.sha256(token.encode()).hexdigest()
        self.data["trusted"] = [
            [d, e] for d, e in self.data["trusted"] if e > time.time() and d != digest
        ][-31:]
        self.data["trusted"].append([digest, time.time() + 30 * 86400])
        self.save()


def display(code):
    return " ".join(code[i : i + 3] for i in range(0, len(code), 3))


class Discovery(asyncio.DatagramProtocol):
    def __init__(self, device_id, fp):
        self.query = PREFIX + device_id.encode()
        self.reply = self.query + b" " + fp.encode()

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        if data == self.query and any(ipaddress.ip_address(addr[0]) in n for n in LAN):
            self.transport.sendto(self.reply, addr)


def lookup(code):
    if not re.fullmatch("[0-9]{9}", code):
        raise ValueError("请输入 9 位设备 ID")
    query = PREFIX + code.encode()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for _ in range(3):
            s.sendto(query, ("255.255.255.255", DISCOVERY_PORT))
            until = time.monotonic() + 0.8
            while time.monotonic() < until:
                s.settimeout(max(0.01, until - time.monotonic()))
                try:
                    data, (ip, port) = s.recvfrom(256)
                except socket.timeout:
                    break
                if (
                    port == DISCOVERY_PORT
                    and re.fullmatch(query + b" [A-F0-9]{64}", data)
                    and any(ipaddress.ip_address(ip) in n for n in LAN)
                ):
                    return "https://" + ip + ":8742", data.split()[-1].decode()
    raise ValueError("找不到这台电脑。请确认两端在同一局域网、对方正在共享。也可用浏览器打开共享地址。")
