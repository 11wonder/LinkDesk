import asyncio
import ipaddress
import os
import queue
import shutil
import socket
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from tkinter import messagebox, simpledialog
from devices import Device, display, lookup

import qrcode
from pathlib import Path
from PIL import Image, ImageTk
from desktop import MAC
from server import Host


def address(vpn):
    if vpn:
        exe = shutil.which("tailscale") or (
            "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
            if MAC
            else os.path.join(os.environ["ProgramFiles"], "Tailscale", "tailscale.exe")
        )
        try:
            ip = (
                subprocess.check_output(
                    [exe, "ip", "-4"],
                    text=True,
                    timeout=5,
                    stderr=subprocess.DEVNULL,
                    creationflags=0 if MAC else subprocess.CREATE_NO_WINDOW,
                )
                .strip()
                .splitlines()[0]
            )
            if ipaddress.ip_address(ip) in ipaddress.ip_network("100.64.0.0/10"):
                return ip
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            pass
        raise RuntimeError("未找到已连接的 Tailscale。请在两端安装并登录，或切换到局域网。")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 80))
        ip = s.getsockname()[0]
    if not any(
        ipaddress.ip_address(ip) in ipaddress.ip_network(n)
        for n in ("192.168.0.0/16", "172.16.0.0/12", "10.0.0.0/8")
    ):
        raise RuntimeError("没有找到局域网地址。请连接 Wi-Fi 并检查 VPN 或代理设置。")
    return ip


BG = "#0c1425"
PANEL = "#152139"
WHITE = "#f5f9ff"
MINT = "#65efd1"
GREY = "#a9bbd5"
BLUE = "#83baff"
FONT = "PingFang SC" if MAC else "Microsoft YaHei"
ASSETS = Path(__file__).with_name("assets")


def create_shortcut():
    """Return False if the same shortcut already exists. Preserve unrelated files."""
    executable = Path(sys.executable)
    frozen = getattr(sys, "frozen", False)
    if MAC:
        app = (
            next((p for p in executable.parents if p.suffix == ".app"), None)
            if frozen
            else None
        )
        if app is None:
            app = Path(__file__).resolve().parent / "dist" / "LinkDesk.app"
        if not (app / "Contents/MacOS/LinkDesk").is_file():
            raise RuntimeError("请先安装或打包 LinkDesk.app，再创建快捷方式。")
        link = Path.home() / "Desktop" / "LinkDesk.app"
        if link.is_symlink() and link.resolve() == app.resolve():
            return False
        link.symlink_to(app, target_is_directory=True)
        return True

    pythonw = executable.with_name("pythonw.exe")
    target = executable if frozen or not pythonw.exists() else pythonw
    script = r"""
$ErrorActionPreference = 'Stop'
$location = Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'LinkDesk.lnk'
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($location)
if (Test-Path -LiteralPath $location) {
  if ($link.TargetPath -eq $env:LD_TARGET -and $link.Arguments -eq $env:LD_ARGS) { exit 2 }
  exit 3
}
$link.TargetPath = $env:LD_TARGET
$link.Arguments = $env:LD_ARGS
$link.WorkingDirectory = $env:LD_DIR
$link.IconLocation = $env:LD_ICON
$link.Save()
"""
    env = dict(
        os.environ,
        LD_TARGET=str(target),
        LD_ARGS="" if frozen else f'-E -s "{Path(__file__).resolve()}"',
        LD_DIR=str(target.parent if frozen else ASSETS.parent),
        LD_ICON=str(target if frozen else ASSETS / "linkdesk.ico") + ",0",
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        env=env,
        creationflags=subprocess.CREATE_NO_WINDOW,
        timeout=12,
    )
    if result.returncode == 3:
        raise FileExistsError()
    if result.returncode == 2:
        return False
    result.check_returncode()
    return True


class Window:
    def __init__(self):
        root = self.root = tk.Tk()
        root.title("LinkDesk  ·  桌面共享")
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self.scale = min(
            1.5,
            max(1, root.winfo_fpixels("1i") / 96),
            root.winfo_screenwidth() / 830,
            root.winfo_screenheight() / 650,
        )
        self.canvas = tk.Canvas(
            root, width=self.px(792), height=self.px(538), bg=BG, highlightthickness=0
        )
        self.canvas.pack()
        root.resizable(False, False)
        self.events = queue.Queue()
        self.stop = self.fp = self.peer_ip = None
        self.closing = self.vpn = self.guide = self.copied = False
        self.profile = Device()
        self.wan = False
        self.discovery_failed = False
        self.phase = "idle"
        self.focus = -1
        self.logo = Image.open(ASSETS / "logo.png")
        self.art = Image.open(ASSETS / "devices.png")
        if not MAC:
            root.iconbitmap(str(ASSETS / "linkdesk.ico"))
        self.canvas.bind("<Motion>", self.hover)
        self.canvas.bind("<Button-1>", self.click)
        root.bind("<Tab>", self.tab)
        root.bind("<Return>", self.enter)
        root.bind("<space>", self.enter)
        root.bind("<Escape>", lambda e: self.help(False))
        root.bind("<F1>", lambda e: self.help(True))
        self.draw()
        root.after(100, self.poll)

    def px(self, x):
        return round(x * self.scale)

    def rect(self, x, y, w, h, c, r=12):
        r = min(r, w / 2, h / 2)
        points = [
            x + r,
            y,
            x + w - r,
            y,
            x + w,
            y,
            x + w,
            y + r,
            x + w,
            y + h - r,
            x + w,
            y + h,
            x + w - r,
            y + h,
            x + r,
            y + h,
            x,
            y + h,
            x,
            y + h - r,
            x,
            y + r,
            x,
            y,
        ]
        self.canvas.create_polygon(
            *map(self.px, points), smooth=True, splinesteps=24, fill=c
        )

    def text(self, x, y, t, size=14, c=WHITE, b=False, anchor="w"):
        self.canvas.create_text(
            self.px(x),
            self.px(y),
            text=t,
            anchor=anchor,
            fill=c,
            font=(FONT, -self.px(size), "bold" if b else "normal"),
        )

    def pic(self, img, x, y, w):
        width = self.px(w)
        photo = ImageTk.PhotoImage(
            img.resize(
                (width, round(width * img.height / img.width)),
                Image.Resampling.NEAREST
                if img.mode == "1"
                else Image.Resampling.LANCZOS,
            )
        )
        self.images.append(photo)
        self.canvas.create_image(self.px(x), self.px(y), image=photo)

    def button(self, x, y, w, h, title, fn, bg=None, fg=BLUE, size=14):
        if bg:
            self.rect(x, y, w, h, bg, 10)
        self.text(x + w / 2, y + h / 2, title, size, fg, True, "center")
        if fn:
            self.targets.append((x, y, w, h, fn))

    def target(self, e):
        for x, y, w, h, fn in self.targets:
            if x <= e.x / self.scale <= x + w and y <= e.y / self.scale <= y + h:
                return fn

    def hover(self, e):
        self.canvas.configure(cursor="hand2" if self.target(e) else "")

    def click(self, e):
        fn = self.target(e)
        if fn:
            fn()

    def tab(self, e):
        self.focus = (self.focus + 1) % len(self.targets)
        x, y, w, h, _ = self.targets[self.focus]
        self.canvas.delete("focus")
        self.canvas.create_rectangle(
            *map(self.px, (x, y, x + w, y + h)), outline=MINT, tags="focus"
        )
        return "break"

    def enter(self, e):
        if self.focus >= 0:
            self.targets[self.focus][-1]()

    def help(self, show):
        self.guide = show
        self.draw()

    def draw(self):
        self.canvas.delete("all")
        self.images = []
        self.targets = []
        self.focus = -1
        self.pic(self.logo, 43, 39, 40)
        self.text(72, 39, "LinkDesk", 23, WHITE, True)
        active = self.phase == "ready"
        state = {
            "idle": "未共享",
            "starting": "启动中",
            "stopping": "停止中",
            "ready": "已连接" if self.peer_ip else "等待连接",
        }[self.phase]
        self.button(195, 20, 154, 38, "连接其他电脑", self.connect_dialog, "#23476c", MINT)
        self.button(362, 20, 162, 38, "创建桌面快捷方式", self.shortcut, "#213452", WHITE)
        self.rect(541, 23, 102, 32, "#163a41" if active else "#1b2a43", 16)
        self.rect(556, 35, 8, 8, MINT if active else "#91a6c3", 4)
        self.text(600, 39, state, 13, MINT if active else GREY, True, "center")
        self.button(
            656,
            20,
            110,
            38,
            "返回主页" if self.guide else "使用说明",
            lambda: self.help(not self.guide),
            "#213452",
            WHITE,
        )
        if self.guide:
            self.instructions()
            return
        self.rect(26, 78, 326, 392, "#182f58", 22)
        self.rect(368, 78, 398, 392, PANEL, 22)
        if active and not self.peer_ip:
            self.text(
                189,
                116,
                "本机 ID   " + display(self.profile.id),
                17,
                WHITE,
                True,
                "center",
            )
            self.rect(86, 143, 206, 206, "white", 16)
            self.pic(self.qr, 189, 246, 192)
            self.text(
                189,
                381,
                ("扫码绑定后输入固定密码" if self.wan else "安卓扫码后输入固定密码")
                if self.profile.fixed
                else "本次配对码",
                14,
                GREY,
                False,
                "center",
            )
            code = "••••••••••" if self.profile.fixed else self.host.pin
            self.text(189, 419, code[:5] + "   " + code[5:], 29, MINT, True, "center")
        else:
            self.pic(self.art, 189, 220, 296)
            self.text(
                189,
                345,
                "正在远程控制" if self.peer_ip else "本机设备 ID",
                16,
                GREY,
                True,
                "center",
            )
            self.text(
                189,
                384,
                self.peer_ip or display(self.profile.id),
                26,
                MINT,
                True,
                "center",
            )
            if self.peer_ip:
                self.text(189, 432, "连接中  ·  密码已隐藏", 13, GREY, False, "center")
            elif self.phase == "idle":
                self.button(
                    92,
                    410,
                    194,
                    40,
                    "管理固定密码" if self.profile.fixed else "设置固定密码",
                    self.password,
                    "#274b75",
                    WHITE,
                )
        if active and self.wan:
            self.text(394, 117, "远程控制中" if self.peer_ip else "公司外网已就绪", 21, WHITE, True)
            self.text(
                394,
                160,
                "外网连接已建立，可随时停止共享。" if self.peer_ip else "手机扫码，或在另一台电脑打开邀请链接。",
                14,
                GREY,
            )
            self.text(394, 208, "公司连接地址", 14, WHITE, True)
            self.text(394, 238, self.profile.data["site"][:38], 15, BLUE)
            if not self.peer_ip:
                self.button(
                    392,
                    270,
                    350,
                    46,
                    "已复制邀请链接" if self.copied else "复制邀请链接",
                    self.copy,
                    "#23476c",
                    MINT,
                )
            self.text(394, 349, "仅分享给可信设备，修改固定密码可撤销邀请。", 13, GREY)
        elif active:
            self.text(394, 117, "设备已连接" if self.peer_ip else "连接桌面", 22, WHITE, True)
            self.text(
                394,
                157,
                "同一时间只允许一台设备控制。"
                if self.peer_ip
                else (
                    "输入固定密码，可选择记住这台设备。"
                    if self.profile.fixed
                    else "安卓扫码后，输入左侧的 10 位配对码。"
                ),
                15,
                GREY,
            )
            self.text(394, 209, "在另一台电脑上连接", 15, WHITE, True)
            self.text(394, 237, "用浏览器打开下方地址，或在局域网输入 ID。", 14, GREY)
            self.rect(392, 260, 350, 48, BG, 10)
            self.text(404, 284, self.host.url, 14)
            self.button(666, 264, 72, 40, "已复制" if self.copied else "复制", self.copy)
            if self.fp:
                self.button(392, 320, 132, 37, "查看证书指纹", self.details, "#223754")
                self.text(
                    535,
                    339,
                    "ID 发现不可用，请扫码" if self.discovery_failed else "校验码  " + self.fp[:8],
                    13,
                    GREY,
                )
            else:
                self.text(394, 340, "请保持两端的 Tailscale 在线。", 14, BLUE)
        else:
            self.text(394, 118, "选择连接方式", 21, WHITE, True)
            self.rect(392, 150, 350, 48, BG, 12)
            for i, name in enumerate(["同一 Wi-Fi", "公司外网", "Tailscale"]):
                selected = i == (1 if self.wan else 2 if self.vpn else 0)
                self.button(
                    396 + 114 * i,
                    154,
                    114,
                    40,
                    name,
                    (lambda v=i: self.select(v == 2, v == 1))
                    if not self.stop
                    else None,
                    "#29456b" if selected else BG,
                    WHITE if selected else GREY,
                    15,
                )
            steps = (
                ["两端安装 Tailscale，登录同一网络", "出门前开启共享，并在常用设备上配对", "让电脑保持开机、唤醒和联网"]
                if self.vpn
                else ["让两台设备连接同一个局域网", "设置固定密码后，点击「开始共享」", "另一端输入本机 ID，安卓也可扫码"]
            )
            if self.wan:
                steps = ["设置固定密码，登记这台电脑", "点击开始共享，首次扫码或发送邀请", "记住常用设备，之后即可一键连接"]
            for i, t in enumerate(steps):
                y = 234 + 43 * i
                self.rect(394, y - 12, 24, 24, "#203c58", 12)
                self.text(406, y, str(i + 1), 13, MINT, True, "center")
                self.text(430, y, t, 15)
            if self.wan:
                self.button(
                    392, 341, 167, 34, "配置公司地址", self.company, "#213452", BLUE, 13
                )
                self.button(
                    572, 341, 170, 34, "复制本机登记码", self.registration, "#213452", BLUE, 13
                )
            elif self.vpn:
                self.button(388, 341, 172, 32, "下载 Tailscale  ↗", self.details)
            else:
                self.text(394, 358, "不设密码时，每次共享使用临时配对码。", 13, GREY)
        caption = {
            "idle": "开始共享",
            "ready": "停止共享",
            "starting": "正在连接 · 点击取消",
            "stopping": "正在停止…",
        }[self.phase]
        self.button(
            392,
            391,
            350,
            54,
            caption,
            self.toggle if self.phase in ("idle", "ready", "starting") else None,
            "#ffac9f" if active else MINT,
            "#0b2333",
            17,
        )
        self.text(28, 503, "请勿泄露密码和配对码。关闭窗口即可停止共享。", 13, GREY)
        if MAC:
            self.text(493, 503, "权限设置", 13, GREY)
            self.button(
                557,
                484,
                104,
                38,
                "屏幕录制 ↗",
                lambda: self.permission("ScreenCapture"),
                size=13,
            )
            self.button(
                660,
                484,
                104,
                38,
                "辅助功能 ↗",
                lambda: self.permission("Accessibility"),
                size=13,
            )

    def instructions(self):
        self.rect(26, 78, 740, 392, PANEL, 20)
        topics = [
            (
                "首次连接",
                "设置固定密码后开始共享。在同一局域网输入设备 ID，核对校验码，或用安卓扫码。",
                "输入固定密码并勾选记住设备，30 天内可快捷连接。改密将撤销所有快捷连接。",
            ),
            (
                "在外面连接",
                "公司外网需要部署协调服务。配置公司地址后，把本机登记码交给负责人授权。",
                "开始共享后，用安卓扫码或打开邀请链接，核实公司域名后输入密码。请保持电脑唤醒。",
            ),
            (
                "如何操作",
                "手机横屏看得更清楚。点按是左键，连点两次可双击。用「键盘」发送中文。",
                "左右滑动工具栏可查看更多操作。点亮「拖动」或「滚动」后，再点一次退出。",
            ),
            (
                "连接失败",
                "检查电脑是否已睡眠，以及是否已有其他设备连接。访客 Wi-Fi 可能隔离设备。",
                "Mac 授权屏幕录制和辅助功能后需重新打开应用。"
                if MAC
                else "请检查 Windows 防火墙是否允许应用在受信任的网络上连接。",
            ),
        ]
        for i, (title, a, b) in enumerate(topics):
            y = 109 + i * 94
            self.text(52, y, title, 16, MINT, True)
            self.text(52, y + 27, a, 14, WHITE)
            self.text(52, y + 50, b, 14, GREY)
        self.button(
            26,
            484,
            170,
            36,
            "下载 Tailscale  ↗",
            lambda: webbrowser.open("https://tailscale.com/download"),
            "#233855",
        )
        if self.phase == "ready":
            self.button(610, 484, 156, 36, "停止共享", self.toggle, "#ffac9f", BG)

    def password(self):
        if self.stop:
            return
        current = self.profile.fixed
        if current:
            old = simpledialog.askstring(
                "管理固定密码", "请输入当前固定密码", show="*", parent=self.root
            )
            if old is None:
                return
            if not self.profile.matches(old):
                messagebox.showerror("LinkDesk", "当前密码不正确。")
                return
        new = simpledialog.askstring(
            "固定密码",
            "请设置 12 至 128 位独立密码。" + ("\n留空可改回临时配对码。" if current else ""),
            show="*",
            parent=self.root,
        )
        if new is None:
            return
        if not new and current:
            if not messagebox.askyesno("关闭固定密码", "撤销所有快捷连接，改用临时配对码？"):
                return
        elif not 12 <= len(new) <= 128 or new.isspace():
            messagebox.showerror("LinkDesk", "密码长度应为 12 至 128 个字符。")
            return
        else:
            repeat = simpledialog.askstring(
                "确认密码", "再次输入新密码。保存后旧的快捷连接将失效。", show="*", parent=self.root
            )
            if repeat is None:
                return
            if new != repeat:
                messagebox.showerror("LinkDesk", "两次密码不同。")
                return
        self.profile.set_password(new or None)
        self.draw()

    def connect_dialog(self):
        win = tk.Toplevel(self.root)
        win.title("连接其他电脑")
        win.configure(bg=PANEL)
        win.transient(self.root)

        def label(text):
            obj = tk.Label(
                win, text=text, bg=PANEL, fg=WHITE, font=(FONT, 14), wraplength=345
            )
            obj.pack(padx=24, pady=8)
            return obj

        if self.profile.data.get("site"):
            tk.Button(
                win,
                text="公司外网 · 打开已绑定设备",
                command=lambda: webbrowser.open(self.profile.data["site"]),
            ).pack(fill="x", padx=30, pady=12)
        label("输入同一局域网内的 9 位设备 ID")
        entry = tk.Entry(win, font=(FONT, 20), width=18, justify="center")
        entry.pack(padx=36, pady=8)
        entry.focus_set()
        status = label("首次外网连接，用浏览器打开对方的邀请链接。")

        def launch(code):
            code = "".join(code.split())
            if code == self.profile.id:
                status.configure(text="这是你自己的 ID，请输入另一台电脑的 ID。")
                return
            status.configure(text="正在查找…")
            action.configure(state="disabled")
            result = queue.Queue()

            def worker():
                try:
                    result.put(lookup(code))
                except (ValueError, OSError) as err:
                    result.put(str(err))

            def finish():
                if result.empty():
                    win.after(100, finish)
                    return
                action.configure(state="normal")
                found = result.get()
                if isinstance(found, str):
                    status.configure(text=found)
                    return
                url, fp = found
                old = self.profile.data.get("recent", {})
                if old.get(code) != fp and not messagebox.askokcancel(
                    "确认设备", f"请与被控电脑核对校验码  {fp[:8]}\n一致后再打开浏览器，检查证书指纹后输入密码。", parent=win
                ):
                    status.configure(text="已取消")
                    return
                self.profile.data["recent"] = {**old, code: fp}
                self.profile.save()
                webbrowser.open(url)
                win.destroy()

            threading.Thread(target=worker, daemon=True).start()
            win.after(100, finish)

        action = tk.Button(win, text="连接电脑", command=lambda: launch(entry.get()))
        action.pack(fill="x", padx=30, pady=10)
        entry.bind("<Return>", lambda e: action.invoke())
        for code in list(self.profile.data.get("recent", {}))[-4:][::-1]:
            tk.Button(
                win, text="最近设备   " + display(code), command=lambda c=code: launch(c)
            ).pack(fill="x", padx=30, pady=5)

    def shortcut(self):
        try:
            created = create_shortcut()
        except FileExistsError:
            messagebox.showwarning("桌面快捷方式", "桌面已有同名项目。请先重命名或移走该项目，再试一次。")
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            messagebox.showerror("创建失败", f"请检查桌面访问权限。\n{exc}")
        else:
            messagebox.showinfo(
                "桌面快捷方式",
                "已创建桌面快捷方式，双击 LinkDesk 即可打开。"
                if created
                else "桌面已有 LinkDesk 快捷方式，无需重复创建。",
            )

    def company(self):
        if self.stop:
            return
        from internet import origin

        site = simpledialog.askstring(
            "公司外网",
            "仅输入可信的公司 HTTPS 域名。",
            initialvalue=self.profile.data.get("site", ""),
            parent=self.root,
        )
        if not site:
            return
        try:
            site = origin(site)
        except ValueError as e:
            messagebox.showerror("LinkDesk", str(e))
            return
        if self.profile.data.get("site") != site:
            self.profile.data.pop("invite", None)
            self.profile.data["trusted"] = []
            self.profile.data["site"] = site
            self.profile.save()

    def registration(self):
        from internet import identity

        _, pub = identity(self.profile)
        self.root.clipboard_clear()
        self.root.clipboard_append(self.profile.id + ":" + pub)
        messagebox.showinfo("登记码已复制", "请把登记码交给公司服务负责人。登记码含本机 ID 和公钥，不含密码。")

    def select(self, vpn, wan=False):
        self.wan = wan
        self.vpn = vpn
        self.draw()

    def permission(self, key):
        subprocess.Popen(
            [
                "open",
                "x-apple.systempreferences:com.apple.preference.security?Privacy_"
                + key,
            ]
        )

    def details(self):
        if self.vpn:
            webbrowser.open("https://tailscale.com/download")
        elif self.fp:
            messagebox.showinfo("证书指纹", "在浏览器中核对 SHA-256 指纹。若不一致，请勿连接。\n\n" + self.fp)

    def copy(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.host.url)
        self.copied = True
        self.draw()
        self.root.after(1600, self.reset_copy)

    def reset_copy(self):
        self.copied = False
        self.draw()

    def toggle(self):
        if self.stop:
            self.stop.set()
            self.guide = False
            self.phase = "stopping"
            self.draw()
            return
        if self.wan:
            if not self.profile.fixed:
                self.password()
                if not self.profile.fixed:
                    return
            if not self.profile.data.get("site"):
                self.company()
                if not self.profile.data.get("site"):
                    return
        if MAC:
            import Quartz as Q

            if not Q.CGPreflightScreenCaptureAccess():
                Q.CGRequestScreenCaptureAccess()
                messagebox.showinfo("需要屏幕录制权限", "请在系统设置中允许 LinkDesk 录制屏幕，然后退出并重新打开程序。")
                return
            if not Q.CGPreflightPostEventAccess():
                Q.CGRequestPostEventAccess()
                self.permission("Accessibility")
                messagebox.showinfo("需要辅助功能权限", "请允许 LinkDesk 控制电脑，然后退出并重新打开程序。")
                return
        self.discovery_failed = False
        self.stop = threading.Event()
        self.phase = "starting"
        self.draw()
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            self.host = Host(
                "127.0.0.1" if self.wan else address(self.vpn),
                self.vpn,
                lambda k, v: self.events.put((k, v)),
                profile=self.profile,
            )
            if self.wan:
                from internet import share

                asyncio.run(share(self.host, self.stop, self.profile.data["site"]))
            else:
                asyncio.run(self.host.run(self.stop))
        except Exception as e:
            self.events.put(("error", str(e)))
        finally:
            self.events.put(("end", None))

    def poll(self):
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "ready":
                self.fp = value
                self.qr = qrcode.make(
                    self.host.url
                    if self.wan
                    else self.host.url + "#" + value + "-" + self.profile.id,
                    box_size=6,
                    border=4,
                ).get_image()
                self.phase = "ready"
            elif kind == "discovery_failed":
                self.discovery_failed = True
            elif kind == "peer":
                self.peer_ip = value
            elif kind == "error" and not self.closing:
                messagebox.showerror("LinkDesk", value)
            elif kind == "end":
                self.stop = self.fp = self.peer_ip = None
                self.phase = "idle"
                if self.closing:
                    self.root.destroy()
                    return
            self.draw()
        self.root.after(80, self.poll)

    def quit(self):
        if self.stop:
            self.closing = True
            self.stop.set()
        else:
            self.root.destroy()


if __name__ == "__main__":
    Window().root.mainloop()
