import asyncio
import ipaddress
import os
import queue
import shutil
import socket
import subprocess
import threading
import tkinter as tk
import webbrowser
from tkinter import messagebox

import qrcode
from PIL import ImageTk
from desktop import MAC
from server import Host


def address(vpn):
    if vpn:
        exe = shutil.which('tailscale') or ('/Applications/Tailscale.app/Contents/MacOS/Tailscale'
              if MAC else os.path.join(os.environ['ProgramFiles'],'Tailscale','tailscale.exe'))
        try:
            ip = subprocess.check_output([exe,'ip','-4'],text=True,timeout=5,
                stderr=subprocess.DEVNULL,creationflags=0 if MAC else subprocess.CREATE_NO_WINDOW).strip().splitlines()[0]
            if ipaddress.ip_address(ip) in ipaddress.ip_network('100.64.0.0/10'):
                return ip
        except (OSError,ValueError,IndexError,subprocess.SubprocessError):
            pass
        raise RuntimeError('未找到已连接的 Tailscale。请在两端安装并登录，或切换到局域网。')
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
        s.connect(('192.0.2.1',80))
        ip = s.getsockname()[0]
    if not any(ipaddress.ip_address(ip) in ipaddress.ip_network(n)
               for n in ('192.168.0.0/16','172.16.0.0/12','10.0.0.0/8')):
        raise RuntimeError('没有找到局域网地址。请连接 Wi-Fi 并检查 VPN 或代理设置。')
    return ip


BG='#101923'
FG='#edf5ff'
MINT='#63e8c4'
GREY='#a6b7cc'
FONT='PingFang SC' if MAC else 'Microsoft YaHei'


class Window:
    def __init__(self):
        root = self.root = tk.Tk()
        root.title('LinkDesk  ·  桌面共享')
        root.configure(bg=BG)
        root.minsize(372,480)
        root.protocol('WM_DELETE_WINDOW',self.quit)
        self.events = queue.Queue()
        self.stop = None
        self.closing = False
        self.vpn = True
        self.label('LinkDesk',24,MINT,True).pack(pady=(20,2))
        self.state = self.label('共享已关闭',14)
        self.state.pack(pady=(0,14))
        modes = tk.Frame(root,bg=BG)
        modes.pack()
        self.remote = self.button(modes,'外出连接',lambda:self.select(True))
        self.local = self.button(modes,'局域网',lambda:self.select(False))
        for btn in (self.remote,self.local):
            btn.pack(side='left',padx=3,ipadx=16,ipady=5)
        self.hint = self.label('',12,GREY)
        self.hint.pack(padx=24,pady=12)
        self.qr = self.label('',13)
        self.qr.pack()
        self.url = self.label('',14,MINT)
        self.url.pack()
        self.url.bind('<Button-1>',self.copy)
        self.code = self.label('',20,FG,True)
        self.code.pack()
        self.action = self.button(root,'开始共享',self.toggle)
        self.action.pack(fill='x',padx=30,pady=12,ipady=10)
        self.help = self.button(root,'安装 Tailscale ↗',self.details)
        self.help.pack(pady=4)
        if MAC:
            row = tk.Frame(root,bg=BG)
            row.pack(pady=4)
            for text,setting in [('屏幕录制','ScreenCapture'),('辅助功能','Accessibility')]:
                self.button(row,text+' ↗',lambda s=setting:self.permission(s)).pack(side='left',padx=4)
        self.label('仅与信任的设备共享  ·  关闭窗口立即停止',11,GREY).pack(pady=(8,18))
        self.select(True)
        root.after(100,self.poll)

    def label(self,text,size,color=FG,bold=False):
        return tk.Label(self.root,text=text,bg=BG,fg=color,wraplength=345,
                        font=(FONT,size,'bold' if bold else 'normal'))

    def button(self,parent,text,fn):
        return tk.Button(parent,text=text,command=fn,font=(FONT,13),relief='flat',
                         bg='#263747',fg='systemButtonText' if MAC else FG,highlightthickness=0)

    def select(self,vpn):
        self.vpn = vpn
        self.remote.configure(text=('✓  ' if vpn else '')+'外出连接')
        self.local.configure(text=('✓  ' if not vpn else '')+'局域网')
        self.hint.configure(text='两端登录同一个 Tailscale 网络。\n出门前开启共享，保持电脑唤醒并记下配对码。' if vpn else
                            '仅在可信的同一局域网中使用。\n浏览器提示自签名证书时，请核对证书指纹。')
        self.help.configure(text='安装 Tailscale ↗' if vpn else '查看证书指纹')

    def permission(self,key):
        subprocess.Popen(['open','x-apple.systempreferences:com.apple.preference.security?Privacy_'+key])

    def details(self):
        if self.vpn:
            webbrowser.open('https://tailscale.com/download')
        else:
            messagebox.showinfo('SHA-256',getattr(self,'fp',None) or '开始共享后可查看。')

    def copy(self,event):
        if self.url['text']:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.host.url)

    def toggle(self):
        if self.stop:
            self.stop.set()
            self.action.configure(state='disabled')
            self.state.configure(text='正在停止…')
            return
        if MAC:
            import Quartz as Q
            if not Q.CGPreflightScreenCaptureAccess():
                Q.CGRequestScreenCaptureAccess()
                messagebox.showinfo('需要屏幕录制权限','请在系统设置中允许 LinkDesk 录制屏幕，然后退出并重新打开程序。')
                return
            if not Q.CGPreflightPostEventAccess():
                Q.CGRequestPostEventAccess()
                self.permission('Accessibility')
                messagebox.showinfo('需要辅助功能权限','请允许 LinkDesk 控制电脑，然后退出并重新打开程序。')
                return
        self.stop = threading.Event()
        for btn in (self.remote,self.local,self.action):
            btn.configure(state='disabled')
        self.state.configure(text='正在启动…')
        threading.Thread(target=self.run,daemon=True).start()

    def run(self):
        try:
            self.host = Host(address(self.vpn),self.vpn,lambda k,v:self.events.put((k,v)))
            asyncio.run(self.host.run(self.stop))
        except Exception as e:
            self.events.put(('error',str(e)))
        finally:
            self.events.put(('end',None))

    def poll(self):
        while not self.events.empty():
            kind,value = self.events.get()
            if kind=='ready':
                self.fp = value
                self.image = ImageTk.PhotoImage(qrcode.make(self.host.url,box_size=5,border=4).get_image())
                self.qr.configure(image=self.image)
                self.url.configure(text=self.host.url,cursor='hand2')
                self.action.configure(text='停止共享',state='normal')
                self.hint.configure(text='手机扫码或在浏览器打开下方地址\n点击地址即可复制，配对码在本次共享期间有效')
                self.peer(None)
            elif kind=='peer':
                self.peer(value)
            elif kind=='error' and not self.closing:
                messagebox.showerror('LinkDesk',value)
            elif kind=='end':
                self.stop = self.fp = None
                if self.closing:
                    self.root.destroy()
                    return
                self.qr.configure(image='')
                self.url.configure(text='')
                self.code.configure(text='')
                self.state.configure(text='共享已关闭')
                for btn in (self.remote,self.local,self.action):
                    btn.configure(state='normal')
                self.action.configure(text='开始共享')
                self.select(self.vpn)
        self.root.after(80,self.poll)

    def peer(self,ip):
        self.state.configure(text='正在控制  ·  '+ip if ip else '共享中  ·  等待连接')
        self.code.configure(text='配对码已隐藏' if ip else '配对码   '+self.host.pin)

    def quit(self):
        if self.stop:
            self.closing = True
            self.stop.set()
        else:
            self.root.destroy()


if __name__=='__main__':
    Window().root.mainloop()
