# LinkDesk 0.5.0 本地构建

在仓库根目录操作。所有产物写入 dist。请勿将签名密钥放入仓库。

- macOS 使用带 Tk 的 Python 3.12 建立 .build 虚拟环境，安装 requirements.txt 和 PyInstaller 后运行 `bash installers/mac.sh`。
- Windows x64 使用 astral-sh/python-build-standalone 的 CPython 3.12.16 20261215 x86_64-pc-windows-msvc-install_only_stripped，解包至 .build/win/python。使用 Python 3.12 的 pip 安装 Windows wheel 到 .build/win/packages。跨平台打包时运行以下命令，最后使用 NSIS 3.13 构建。
- 安卓使用 JDK 22 和 Android SDK Build Tools 35.0.0、Platform 35。将构建工具目录放到 .build/sdk/android-15，将平台目录放到 .build/sdk/android-35。在 .build/sdk 放入 Maven Central 的 ZXing core 3.5.3、OkHttp 3.14.9、Okio 1.17.5 三个 jar，运行 `bash android/build.sh`。首次生成本地签名文件，需安全备份 ~/.linkdesk-signing 才能持续覆盖升级。

```sh
python3.12 -m pip install --platform win_amd64 --only-binary=:all: --target .build/win/packages --no-compile aiohttp 'mss<11' pillow qrcode cryptography six
python3.12 -m pip install --no-deps --target .build/win/packages --no-compile pynput==1.8.2
python3.12 -m pip install --platform win_amd64 --only-binary=:all: --target .build/win/rtc --no-compile 'aiortc>=1.14,<2' certifi
LC_ALL=en_US.UTF-8 makensis installers/windows.nsi
```
