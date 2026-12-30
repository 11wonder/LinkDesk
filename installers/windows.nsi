Unicode true
Name "LinkDesk"
Icon "../assets/linkdesk.ico"
OutFile "../dist/LinkDesk-Setup-x64.exe"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\LinkDesk"
SetCompressor /SOLID lzma
SetCompressorDictSize 8
ShowInstDetails nevershow
AutoCloseWindow true
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles
Section
 SetOutPath "$INSTDIR\runtime"
 File /r "../.build/win/python/*"
 SetOutPath "$INSTDIR\runtime\Lib\site-packages"
 File /r "../.build/win/packages/*"
 File /r "../.build/win/rtc/*"
 SetOutPath "$INSTDIR"
 SetOutPath "$INSTDIR\assets"
 File "../assets/*.png"
 File "../assets/linkdesk.ico"
 SetOutPath "$INSTDIR"
 File "../linkdesk.py"
 File "../desktop.py"
 File "../devices.py"
 File "../internet.py"
 File "../server.py"
 File "../viewer.html"
 File "../README.md"
 WriteUninstaller "$INSTDIR\Uninstall.exe"
 CreateShortcut "$DESKTOP\LinkDesk.lnk" "$INSTDIR\runtime\pythonw.exe" '-E -s "$INSTDIR\linkdesk.py"' "$INSTDIR\assets\linkdesk.ico"
 CreateShortcut "$SMPROGRAMS\LinkDesk.lnk" "$INSTDIR\runtime\pythonw.exe" '-E -s "$INSTDIR\linkdesk.py"' "$INSTDIR\assets\linkdesk.ico"
 WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\LinkDesk" "DisplayIcon" "$INSTDIR\assets\linkdesk.ico"
 WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\LinkDesk" "DisplayName" "LinkDesk"
 WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\LinkDesk" "UninstallString" '"$INSTDIR\Uninstall.exe"'
 Exec '"$INSTDIR\runtime\pythonw.exe" -E -s "$INSTDIR\linkdesk.py"'
SectionEnd
Section "Uninstall"
 Delete "$DESKTOP\LinkDesk.lnk"
 Delete "$SMPROGRAMS\LinkDesk.lnk"
 DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\LinkDesk"
 RMDir /r "$INSTDIR\runtime"
 RMDir /r "$INSTDIR\__pycache__"
 RMDir /r "$INSTDIR\assets"
 Delete "$INSTDIR\linkdesk.py"
 Delete "$INSTDIR\desktop.py"
 Delete "$INSTDIR\devices.py"
 Delete "$INSTDIR\internet.py"
 Delete "$INSTDIR\server.py"
 Delete "$INSTDIR\viewer.html"
 Delete "$INSTDIR\README.md"
 Delete "$INSTDIR\Uninstall.exe"
 RMDir "$INSTDIR"
SectionEnd
