# LinkDesk 远程桌面

在被控电脑运行 LinkDesk。安卓手机、Mac 和 Windows 电脑均可用 Chrome 或 Edge 访问控制页。每台被控电脑单独启动，使用自己的地址和配对码。一次允许一台设备控制主屏幕。

## 启动被控端

- **Mac（Apple 芯片）** 解压后打开 LinkDesk.app。点击「开始共享」时按提示在「系统设置 → 隐私与安全性」允许 LinkDesk 使用「屏幕录制」和「辅助功能」。每次授权后退出再打开。当前版本是本地构建，未做 Apple 公证。
- **Windows 10/11** 先安装 [Python 3.12](https://www.python.org/downloads/windows/)，保留 pip、Tcl/Tk 和 Python Launcher。解压整个文件夹后双击 Start-Windows.cmd。首次启动联网安装依赖。需要单独的 EXE 时，双击 Build-Windows.cmd，生成文件在 dist/LinkDesk.exe。防火墙如有提示，仅允许所需的受信任网络。
- **源码运行** 用带 Tk 的 Python 3.12 创建并激活虚拟环境，执行 `python -m pip install -r requirements.txt` 和 `python linkdesk.py`。Mac 本地打包可安装 PyInstaller 后执行 `python -m PyInstaller -w --name LinkDesk --osx-bundle-identifier com.linkdesk.desktop --add-data "viewer.html:." linkdesk.py`。

## 外出连接

1. 在被控电脑和控制设备安装 [Tailscale](https://tailscale.com/download)，登录同一个私人网络并保持连接。Mac 请使用放在「应用程序」中的 Tailscale，或确保 tailscale 命令可用。[官方快速入门](https://tailscale.com/docs/how-to/quickstart)
2. 在被控电脑选「外出连接」，点击「开始共享」。手机扫码打开页面，或在另一台电脑浏览器完整输入显示的地址。此模式使用 Tailscale 加密隧道，应用层地址为 http://100.x.x.x:8742。无需在路由器开放端口。不要将服务转发到公网。
3. 输入 10 位配对码。二维码只含地址。出门前收藏地址、妥善保存配对码，并切到手机移动数据试连一次。保持被控电脑通电、唤醒、登录且应用运行。睡眠、重启或退出程序都会中断连接。系统锁屏、登录窗口及 Windows UAC 安全桌面不保证可操作。
4. 浏览器「断开」允许稍后使用原码重连。主机「停止共享」或退出程序会终止服务，下次启动共享会重新生成配对码。任何知道配对码且能访问该地址的人都可以操作桌面，请勿分享配对码或主机界面截图。

## 同一 Wi-Fi

选择「局域网」后开始共享，使用显示的 https 地址。此模式不需要 Tailscale。每次启动使用临时自签名证书，浏览器可能提示证书不受信任。仅在可信局域网中使用，核对地址，并将浏览器证书的 SHA-256 指纹与主机「查看证书指纹」所示值核对。无法核对时请改用外出连接。若找不到地址，检查代理、VPN、访客 Wi-Fi 设备隔离和防火墙。

## 操作

- 手机上横屏使用效果更好。点按为左键，连点两次为双击。「右键」生效一次。「拖动」和「滚动」为持续模式，再点一次关闭。底部工具栏可横向滑动。
- 点「键盘」输入中文并发送，每次最多 500 字。复制和粘贴操作使用被控电脑的剪贴板。电脑端可直接使用鼠标和键盘，浏览器或系统保留的快捷键可能无法转发。
- 点「高清」可切换到「流畅」以减少流量。画面以 JPEG 传输，最高约 12 帧/秒，实际速度受网络和屏幕尺寸影响。暂不传输声音、文件或多屏画面。
- 测试脚本 test_viewer.py 需要 Chrome 和 Python playwright 包。它只在回环地址使用模拟画面，不会操作真实桌面。
