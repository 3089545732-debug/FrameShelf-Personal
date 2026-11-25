Unicode true
!include "MUI2.nsh"
!include "x64.nsh"
Name "FrameShelf 个人版"
OutFile "@OUTPUT@"
InstallDir "$LOCALAPPDATA\Programs\FrameShelf Personal"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 32
VIProductVersion "0.39.1.0"
VIAddVersionKey /LANG=1033 "ProductName" "FrameShelf Personal"
VIAddVersionKey /LANG=1033 "FileVersion" "0.39.1"
VIAddVersionKey /LANG=1033 "FileDescription" "FrameShelf Personal @ARCH@ setup"
VIAddVersionKey /LANG=1033 "LegalCopyright" "FrameShelf contributors"
!define MUI_ICON "@STAGE@\resources\AppIcon.ico"
!define MUI_UNICON "@STAGE@\resources\AppIcon.ico"
!define MUI_ABORTWARNING
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"
!insertmacro MUI_LANGUAGE "English"
Function .onInit
 SetShellVarContext current
 @CHECK_ARCH@
FunctionEnd
Section "FrameShelf Personal"
 IfFileExists "$INSTDIR\*.*" 0 owned
 IfFileExists "$INSTDIR\.frameshelf-personal-install" owned 0
 MessageBox MB_OK|MB_ICONSTOP "所选目录已有其他内容，请选择一个空目录。安装不会覆盖其他版本或资料。"
 Abort
 owned:
 SetOutPath "$INSTDIR"
 File /r "@STAGE@\*.*"
 FileOpen $0 "$INSTDIR\.frameshelf-personal-install" w
 FileWrite $0 "FrameShelf Personal 0.39.1 @ARCH@$\r$\n"
 FileClose $0
 WriteUninstaller "$INSTDIR\Uninstall.exe"
 CreateDirectory "$SMPROGRAMS\FrameShelf 个人版"
 CreateShortcut "$SMPROGRAMS\FrameShelf 个人版\FrameShelf 个人版.lnk" "$INSTDIR\pythonw.exe" '"$INSTDIR\FrameShelf.pyw"' "$INSTDIR\resources\AppIcon.ico"
 CreateShortcut "$SMPROGRAMS\FrameShelf 个人版\卸载.lnk" "$INSTDIR\Uninstall.exe"
 WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\FrameShelfPersonal" "DisplayName" "FrameShelf 个人版"
 WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\FrameShelfPersonal" "DisplayVersion" "0.39.1"
 WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\FrameShelfPersonal" "InstallLocation" "$INSTDIR"
 WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\FrameShelfPersonal" "UninstallString" '"$INSTDIR\Uninstall.exe"'
 WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\FrameShelfPersonal" "DisplayIcon" "$INSTDIR\resources\AppIcon.ico"
 WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\FrameShelfPersonal" "NoModify" 1
 WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\FrameShelfPersonal" "NoRepair" 1
SectionEnd
Section "Uninstall"
 SetShellVarContext current
 IfFileExists "$INSTDIR\.frameshelf-personal-install" 0 keep
 RMDir /r "$SMPROGRAMS\FrameShelf 个人版"
 DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\FrameShelfPersonal"
 RMDir /r "$INSTDIR"
 keep:
SectionEnd
