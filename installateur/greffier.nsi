Unicode true
!ifndef VERSION
  !define VERSION "2.2.0"
!endif
!include "MUI2.nsh"
!include "x64.nsh"
!include "LogicLib.nsh"
!include "WinVer.nsh"
Name "Greffier"
OutFile "..\construction\Greffier-Installation.exe"
InstallDir "$LOCALAPPDATA\Programs\Greffier"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText " "
!define CLE "Software\Microsoft\Windows\CurrentVersion\Uninstall\Greffier"
!define MUI_ICON "greffier.ico"
!define MUI_UNICON "greffier.ico"
!define MUI_WELCOMEPAGE_TITLE "Installer Greffier"
!define MUI_WELCOMEPAGE_TEXT "Greffier enregistre vos réunions, les transcrit, reconnaît les voix et rédige le compte rendu.$\r$\n$\r$\nL'installation est faite pour votre compte et ne demande pas de droits d'administrateur."
!define MUI_FINISHPAGE_TITLE "Greffier est installé"
!define MUI_FINISHPAGE_TEXT "Au premier démarrage, Greffier télécharge la transcription (0,5 Go) et vous demande où rédiger les comptes rendus."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Ouvrir Greffier"
!define MUI_FINISHPAGE_RUN_FUNCTION Ouvrir
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "French"
VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=1036 "ProductName" "Greffier"
VIAddVersionKey /LANG=1036 "FileDescription" "Installation de Greffier"
VIAddVersionKey /LANG=1036 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1036 "LegalCopyright" "Usage personnel"

Function Ouvrir
  ExecShell "" "$SMPROGRAMS\Greffier.lnk"
FunctionEnd

Function .onInit
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP "Greffier demande Windows 10 ou 11, en 64 bits." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

!macro VerifieFerme
  ; Windows refuse de supprimer pythonw.exe tant que Greffier tourne
  boucle:
    Delete "$INSTDIR\python\pythonw.exe"
    ${If} ${FileExists} "$INSTDIR\python\pythonw.exe"
      MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Greffier est encore ouvert. Fermez sa fenêtre, attendez une minute, puis réessayez." /SD IDCANCEL IDRETRY boucle
      Abort
    ${EndIf}
!macroend

Section
  !insertmacro VerifieFerme
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\app"
  SetOutPath "$INSTDIR"
  File greffier.ico
  File ..\Greffier.pyw
  File ..\LISEZMOI.md
  File /r /x __pycache__ ..\app
  File /r /x __pycache__ ..\construction\python
  CreateShortCut "$SMPROGRAMS\Greffier.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\Greffier.pyw"' "$INSTDIR\greffier.ico"
  CreateShortCut "$DESKTOP\Greffier.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\Greffier.pyw"' "$INSTDIR\greffier.ico"
  ; modèles de voix fournis ; la transcription (0,5 Go) est téléchargée au premier démarrage
  SetOutPath "$LOCALAPPDATA\Greffier\modeles"
  File /r ..\construction\modeles\*.*
  SetOutPath "$INSTDIR"
  WriteUninstaller "$INSTDIR\Desinstaller.exe"
  WriteRegStr HKCU "${CLE}" "DisplayName" "Greffier"
  WriteRegStr HKCU "${CLE}" "DisplayIcon" "$INSTDIR\greffier.ico"
  WriteRegStr HKCU "${CLE}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${CLE}" "UninstallString" '"$INSTDIR\Desinstaller.exe"'
  WriteRegStr HKCU "${CLE}" "QuietUninstallString" '"$INSTDIR\Desinstaller.exe" /S'
  WriteRegDWORD HKCU "${CLE}" "NoModify" 1
  WriteRegDWORD HKCU "${CLE}" "NoRepair" 1
  WriteRegDWORD HKCU "${CLE}" "EstimatedSize" 290000
SectionEnd

Section "Uninstall"
  !insertmacro VerifieFerme
  Delete "$SMPROGRAMS\Greffier.lnk"
  Delete "$DESKTOP\Greffier.lnk"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\app"
  Delete "$INSTDIR\greffier.ico"
  Delete "$INSTDIR\Greffier.pyw"
  Delete "$INSTDIR\LISEZMOI.md"
  Delete "$INSTDIR\Desinstaller.exe"
  RMDir "$INSTDIR"
  RMDir /r "$LOCALAPPDATA\Greffier\modeles"
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Supprimer aussi vos réunions et les voix mémorisées ? Cette suppression est définitive." /SD IDNO IDNO garde
  RMDir /r "$LOCALAPPDATA\Greffier\donnees"
  Delete "$LOCALAPPDATA\Greffier\journal.txt"
  RMDir "$LOCALAPPDATA\Greffier"
  garde:
  DeleteRegKey HKCU "${CLE}"
SectionEnd
