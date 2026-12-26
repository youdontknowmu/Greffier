Unicode true
!ifndef VERSION
  !define VERSION "2.2.1"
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

; Greffier peut tourner sans fenêtre (fin de traitement, blocage). On cherche ses programmes par leur dossier.
; Surtout ne pas fermer toute l'arborescence : la fenêtre Edge en fait partie, avec les onglets de l'utilisateur.
!macro FermeGreffier
  System::Call 'Kernel32::SetEnvironmentVariable(t "GREFFIER_INSTALLE", t "$INSTDIR\")'
  ${DisableX64FSRedirection}
  nsExec::ExecToStack `"$WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$$t = Get-CimInstance Win32_Process; $$g = @($$t | Where-Object { $$_.Name -match '^(pythonw?|Greffier)\.exe$$' -and $$_.ExecutablePath -and $$_.ExecutablePath.StartsWith($$env:GREFFIER_INSTALLE, [StringComparison]::OrdinalIgnoreCase) }); exit $$g.Count"`
  Pop $0
  Pop $1
  ${If} $0 != "error"
  ${AndIf} $0 != "timeout"
  ${AndIf} $0 > 0
    MessageBox MB_OKCANCEL|MB_ICONQUESTION "Greffier est ouvert, peut-être sans fenêtre visible.$\r$\n$\r$\nLe fermer maintenant ? Un traitement ou un enregistrement en cours sera interrompu. Le son déjà enregistré est conservé." /SD IDOK IDOK ferme
    ${EnableX64FSRedirection}
    Abort
  ferme:
    nsExec::ExecToStack `"$WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$$t = Get-CimInstance Win32_Process; $$g = @($$t | Where-Object { $$_.Name -match '^(pythonw?|Greffier)\.exe$$' -and $$_.ExecutablePath -and $$_.ExecutablePath.StartsWith($$env:GREFFIER_INSTALLE, [StringComparison]::OrdinalIgnoreCase) }); foreach ($$p in $$g) { $$t | Where-Object { $$_.ParentProcessId -eq $$p.ProcessId -and $$_.Name -eq 'ollama.exe' } | ForEach-Object { taskkill /PID $$_.ProcessId /T /F }; Stop-Process -Id $$p.ProcessId -Force; Wait-Process -Id $$p.ProcessId -Timeout 10 -ErrorAction SilentlyContinue }"`
    Pop $0
    Pop $1
  ${EndIf}
  ${EnableX64FSRedirection}
!macroend

; Efface les versions précédentes. Un fichier retenu par Windows ou un antivirus reste en place sans rien bloquer :
; il sera effacé à la prochaine installation.
!macro EffaceVersions
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\app"
  Delete "$INSTDIR\Greffier.pyw"
  FindFirst $0 $1 "$INSTDIR\programme*"
  ${DoWhile} $1 != ""
    RMDir /r "$INSTDIR\$1"
    FindNext $0 $1
  ${Loop}
  FindClose $0
!macroend

Section
  !insertmacro FermeGreffier
  !insertmacro EffaceVersions
  StrCpy $R0 "$INSTDIR\programme"
  ${If} ${FileExists} "$R0\*.*"
    System::Call 'Kernel32::GetTickCount() i.r1'
    StrCpy $R0 "$INSTDIR\programme-$1"
  ${EndIf}
  SetOutPath "$INSTDIR"
  File greffier.ico
  File ..\LISEZMOI.md
  SetOutPath "$R0"
  File ..\Greffier.pyw
  File /r /x __pycache__ ..\app
  File /r /x __pycache__ ..\construction\python
  ; sous ce nom, Greffier se reconnaît dans le Gestionnaire des tâches (onglet Détails)
  Rename "$R0\python\pythonw.exe" "$R0\python\Greffier.exe"
  CreateShortCut "$SMPROGRAMS\Greffier.lnk" "$R0\python\Greffier.exe" '"$R0\Greffier.pyw"' "$INSTDIR\greffier.ico"
  CreateShortCut "$DESKTOP\Greffier.lnk" "$R0\python\Greffier.exe" '"$R0\Greffier.pyw"' "$INSTDIR\greffier.ico"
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
  !insertmacro FermeGreffier
  Delete "$SMPROGRAMS\Greffier.lnk"
  Delete "$DESKTOP\Greffier.lnk"
  !insertmacro EffaceVersions
  Delete "$INSTDIR\greffier.ico"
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
