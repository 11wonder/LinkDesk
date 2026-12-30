#!/bin/bash
set -eu
.build/bin/pyinstaller -y -w --name LinkDesk --icon assets/linkdesk.icns --add-data "assets:assets" --collect-all aiortc --collect-all av --exclude-module pynput --osx-bundle-identifier com.linkdesk.desktop --add-data 'viewer.html:.' linkdesk.py
codesign --verify --deep --strict dist/LinkDesk.app
pkgbuild --component dist/LinkDesk.app --install-location /Applications --identifier com.linkdesk.desktop --version 0.5.0 dist/LinkDesk-Mac-arm64.pkg
