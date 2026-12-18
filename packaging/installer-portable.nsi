; NSIS 跨平台构建脚本：把便携 Python 运行时 + 应用打包成 Windows 安装程序。
; 用法（可在 macOS/Linux/Windows 上执行）：
;   makensis -DSTAGE_DIR=/path/to/stage -DOUT_FILE=/path/to/out.exe \
;            -DICON_FILE=/path/to/icon.ico packaging/installer-portable.nsi
!ifndef STAGE_DIR
  !define STAGE_DIR "/tmp/winbuild/xiangqi-stage"
!endif
!ifndef OUT_FILE
  !define OUT_FILE "JJXiangqi-Setup-0.3.0.exe"
!endif
!ifndef ICON_FILE
  !define ICON_FILE "assets/icon.ico"
!endif

!define APP_NAME "JJ象棋助手"
!define APP_VERSION "0.3.0"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\JJXiangqi"

Unicode True
Name "${APP_NAME}"
OutFile "${OUT_FILE}"
VIProductVersion "0.3.0.0"
VIAddVersionKey "ProductName" "${APP_NAME}"
VIAddVersionKey "FileDescription" "${APP_NAME} Windows 安装程序"
VIAddVersionKey "FileVersion" "${APP_VERSION}.0"
VIAddVersionKey "ProductVersion" "${APP_VERSION}"
InstallDir "$LOCALAPPDATA\Programs\JJXiangqi"
InstallDirRegKey HKCU "Software\JJXiangqi" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ShowInstDetails show
ShowUninstDetails show

!include "MUI2.nsh"
!define MUI_ICON "${ICON_FILE}"
!define MUI_UNICON "${ICON_FILE}"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\pythonw.exe"
!define MUI_FINISHPAGE_RUN_PARAMETERS "-m jj_assistant.client"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Section "安装 ${APP_NAME}" SecMain
  SetOutPath "$INSTDIR"
  File /r "${STAGE_DIR}/*.*"

  WriteRegStr HKCU "Software\JJXiangqi" "InstallDir" "$INSTDIR"

  CreateDirectory "$SMPROGRAMS\JJ象棋助手"
  CreateShortCut "$SMPROGRAMS\JJ象棋助手\JJ象棋助手.lnk" "$INSTDIR\pythonw.exe" "-m jj_assistant.client" "$INSTDIR\assets\icon.ico" 0
  CreateShortCut "$DESKTOP\JJ象棋助手.lnk" "$INSTDIR\pythonw.exe" "-m jj_assistant.client" "$INSTDIR\assets\icon.ico" 0
  WriteUninstaller "$INSTDIR\uninstall.exe"
  CreateShortCut "$SMPROGRAMS\JJ象棋助手\卸载 JJ象棋助手.lnk" "$INSTDIR\uninstall.exe"

  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "JJ Xiangqi Assistant"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\assets\icon.ico"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  Delete "$DESKTOP\JJ象棋助手.lnk"
  RMDir /r "$SMPROGRAMS\JJ象棋助手"
  RMDir /r "$INSTDIR"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  DeleteRegKey HKCU "Software\JJXiangqi"
SectionEnd
