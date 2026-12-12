Unicode true
!include "MUI2.nsh"
!include "nsDialogs.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"
Name "LCP Mini-PC 2.1"
OutFile "../LCP-MiniPC-Setup-v2.1.exe"
InstallDir "$LOCALAPPDATA\LCP\MiniPC"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ShowInstDetails show
BrandingText "LCP Knop | Dalton"
VIProductVersion "2.1.0.0"
VIAddVersionKey "ProductName" "LCP Mini-PC"
VIAddVersionKey "FileDescription" "LCP Mini-PC installatie"
VIAddVersionKey "FileVersion" "2.1.0.0"
VIAddVersionKey "LegalCopyright" "LCP Knop"
Var BackupInput
Var BackupFile
Var PortInput
Var Port
Var ConfirmInput
Var Confirmed
Var Result
!define MUI_WELCOMEPAGE_TITLE "LCP Knop op je mini-pc installeren"
!define MUI_WELCOMEPAGE_TEXT "Deze wizard installeert jouw bestaande LCP-oproepsysteem, Zigbee2MQTT en de sensorworker. De bestaande iPhone-meldingen blijven behouden. Online lichtbeheer is optioneel en vereist een gepubliceerde LCP-uitbreiding.$\r$\n$\r$\nMaak eerst op de werklaptop een overdracht met LCP-Werklaptop-Beheer. Zet de originele Sonoff USB-dongle over naar de mini-pc. Internet is nodig bij deze eenmalige installatie en voor iPhone-meldingen.$\r$\n$\r$\nInstalleer alleen op een computer en netwerk waarvoor je toestemming hebt. Er wordt geen Windows-beveiliging uitgeschakeld."
!define MUI_FINISHPAGE_TITLE "LCP Mini-PC geinstalleerd"
!define MUI_FINISHPAGE_TEXT "Zigbee, backend en de vijf LCP-apparaten zijn online bevestigd.$\r$\n$\r$\nTest nu de echte oproepknop en de drie actieve deursensoren op je iPhone. Daarna is de overdracht daadwerkelijk geaccepteerd.$\r$\n$\r$\nLCP start automatisch zodra je met dit Windows-account inlogt. De bediening staat in het Startmenu onder LCP Mini-PC."
!insertmacro MUI_PAGE_WELCOME
Page custom TransferPage TransferLeave
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_LANGUAGE "Dutch"

Function .onInit
  SetShellVarContext current
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Dit installatiepakket werkt op Windows 64-bit."
    Abort
  ${EndIf}
  IfFileExists "$INSTDIR\private\setup.complete" 0 +3
    MessageBox MB_ICONINFORMATION "LCP Mini-PC is al geinstalleerd. Gebruik de snelkoppelingen in het Startmenu. Er wordt niets overschreven."
    Abort
  IfFileExists "$INSTDIR\*.*" 0 done
  IfFileExists "$INSTDIR\setup.pending" done 0
  MessageBox MB_ICONSTOP "De installatiemap bestaat al en is niet herkenbaar als een eerdere LCP-installatiepoging. Er wordt niets overschreven."
  Abort
  done:
FunctionEnd

Function DetectPort
  nsExec::ExecToStack /TIMEOUT=20000 `"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -Command "$$items=@(Get-CimInstance Win32_PnPEntity | Where-Object {$$_.PNPDeviceID -like 'USB\VID_10C4&PID_EA60*' -and $$_.Name -match 'COM[0-9]+'}); if($$items.Count -eq 1){[Console]::Write([regex]::Match($$items[0].Name,'COM[0-9]+').Value)}"`
  Pop $0
  Pop $1
  ${If} $0 == "0"
    ${If} $1 != ""
      ${NSD_SetText} $PortInput $1
    ${EndIf}
  ${EndIf}
FunctionEnd
Function BrowseBackup
  nsDialogs::SelectFileDialog open "$BackupFile" "LCP-overdracht (*.zip)|*.zip"
  Pop $0
  ${If} $0 != "error"
    StrCpy $BackupFile $0
    ${NSD_SetText} $BackupInput $0
  ${EndIf}
FunctionEnd
Function TransferPage
  !insertmacro MUI_HEADER_TEXT "Bestaande installatie overnemen" "Selecteer de overdracht en de originele USB-dongle."
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateLabel} 0 0 100% 20u "1. Kies het ZIP-bestand dat op de oude werklaptop is gemaakt."
  Pop $0
  ${NSD_CreateFileRequest} 0 22u 79% 13u "$BackupFile"
  Pop $BackupInput
  ${NSD_CreateBrowseButton} 81% 22u 19% 13u "Bladeren..."
  Pop $0
  ${NSD_OnClick} $0 BrowseBackup
  ${NSD_CreateLabel} 0 48u 100% 25u "2. Sluit dezelfde Sonoff USB-ontvanger aan op de HP. De COM-poort wordt automatisch gezocht. Indien nodig: controleer Apparaatbeheer."
  Pop $0
  ${NSD_CreateText} 0 77u 55% 13u "$Port"
  Pop $PortInput
  ${NSD_CreateButton} 57% 77u 43% 13u "COM-poort zoeken"
  Pop $0
  ${NSD_OnClick} $0 DetectPort
  ${NSD_CreateCheckbox} 0 102u 100% 22u "De originele dongle is uit de oude laptop/docking gehaald en op deze mini-pc aangesloten."
  Pop $ConfirmInput
  ${NSD_SetState} $ConfirmInput $Confirmed
  ${NSD_CreateLabel} 0 134u 100% 25u "Geen hernieuwde Zigbee-koppeling of firmwareflash. Het bestaande netwerk blijft behouden. De eerste installatie kan enkele minuten duren."
  Pop $0
  Call DetectPort
  nsDialogs::Show
FunctionEnd
Function TransferLeave
  ${NSD_GetText} $BackupInput $BackupFile
  ${NSD_GetText} $PortInput $Port
  ${NSD_GetState} $ConfirmInput $Confirmed
  IfFileExists "$BackupFile" +3
    MessageBox MB_ICONEXCLAMATION "Kies eerst het LCP-overdrachtsbestand."
    Abort
  ${If} $Port == ""
    MessageBox MB_ICONEXCLAMATION "Windows heeft nog geen COM-poort gevonden. Wacht op de USB-driver, controleer Apparaatbeheer of laat ICT de Sonoff CP210x-driver installeren."
    Abort
  ${EndIf}
  ${If} $Confirmed != ${BST_CHECKED}
    MessageBox MB_ICONEXCLAMATION "Bevestig dat de originele dongle is overgezet."
    Abort
  ${EndIf}
FunctionEnd

Section "LCP installeren"
  SetOutPath "$INSTDIR"
  FileOpen $0 "$INSTDIR\setup.pending" w
  FileWrite $0 "LCP Mini-PC 2.1 installatie in voorbereiding"
  FileClose $0
  DetailPrint "Programmabestanden en ingebouwde runtimes uitpakken..."
  File /r "payload\*.*"
  DetailPrint "Overdrachtsbestand controleren en Zigbee-netwerk terugzetten..."
  nsExec::ExecToLog /TIMEOUT=60000 '"$INSTDIR\runtime\python.exe" "$INSTDIR\support\migration.py" import "$BackupFile"'
  Pop $Result
  ${If} $Result != "0"
    MessageBox MB_ICONSTOP "De overdracht is niet gelukt. Er is geen Zigbee-netwerk gestart. Controleer het overdrachtsbestand en open de setup opnieuw."
    Abort
  ${EndIf}
  DetailPrint "LCP, lokale MQTT en Zigbee2MQTT voorbereiden..."
  nsExec::ExecToLog /TIMEOUT=900000 '"$INSTDIR\node-v24.22.0-win-x64\node.exe" --use-system-ca "$INSTDIR\support\install.mjs" "$Port"'
  Pop $Result
  ${If} $Result != "0"
    MessageBox MB_ICONSTOP "Installatie niet voltooid. Controleer internet, USB en het LCP-rapport in de installatiemap. Start deze wizard daarna opnieuw met dezelfde overdracht. Er wordt niets naar fabrieksinstellingen teruggezet."
    Abort
  ${EndIf}
  DetailPrint "Meld je eenmalig aan met je bestaande LCP-account..."
  ExecWait '"$INSTDIR\runtime\pythonw.exe" "$INSTDIR\support\account.py" setup-gui' $Result
  ${If} $Result != "0"
    MessageBox MB_ICONSTOP "Aanmelden niet afgerond. Start de installatiewizard opnieuw wanneer je kunt aanmelden."
    Abort
  ${EndIf}
  DetailPrint "Ontvanger opstarten en echte verbindingen controleren (max. ongeveer twee minuten)..."
  ExecWait '"$INSTDIR\runtime\pythonw.exe" "$INSTDIR\support\manage.py" setup-start' $Result
  ${If} $Result != "0"
    MessageBox MB_ICONSTOP "De installatie is voorbereid, maar de actuele verbindingen zijn niet allemaal bevestigd. Herstel internet/USB en probeer de wizard opnieuw. Automatisch starten is nog niet geactiveerd."
    Abort
  ${EndIf}
  DetailPrint "Startmenu en automatisch starten na Windows-aanmelding instellen..."
  CreateDirectory "$SMPROGRAMS\LCP Mini-PC"
  CreateShortcut "$SMPROGRAMS\LCP Mini-PC\LCP status.lnk" "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\support\manage.py" status'
  CreateShortcut "$SMPROGRAMS\LCP Mini-PC\LCP starten.lnk" "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\support\manage.py" start'
  CreateShortcut "$SMPROGRAMS\LCP Mini-PC\LCP stoppen.lnk" "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\support\manage.py" stop'
  CreateShortcut "$SMPROGRAMS\LCP Mini-PC\Zigbee2MQTT bedienen.lnk" "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\support\manage.py" frontend'
  CreateShortcut "$SMPROGRAMS\LCP Mini-PC\LCP testoproep.lnk" "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\support\manage.py" test'
  CreateShortcut "$SMPROGRAMS\LCP Mini-PC\Online lichtbeheer instellen.lnk" "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\support\lighting_agent.py" configure'
  CreateShortcut "$SMPROGRAMS\LCP Mini-PC\Online lichtbeheer uitschakelen.lnk" "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\support\lighting_agent.py" disable'
  CreateShortcut "$SMPROGRAMS\LCP Mini-PC\LCP rapport.lnk" "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\support\manage.py" report'
  CreateShortcut "$DESKTOP\LCP status.lnk" "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\support\manage.py" status'
  CreateShortcut "$SMSTARTUP\LCP Mini-PC.lnk" "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\support\manage.py" autostart'
  IfFileExists "$SMSTARTUP\LCP Mini-PC.lnk" +4
    ExecWait '"$INSTDIR\runtime\pythonw.exe" "$INSTDIR\support\manage.py" stop-silent' $Result
    MessageBox MB_ICONSTOP "Automatisch starten kon niet worden ingesteld. IT-beleid kan dit beperken. De installatie is nog niet volledig bevestigd."
    Abort
  FileOpen $0 "$INSTDIR\private\setup.complete" w
  FileWrite $0 "LCP Mini-PC 2.1; verbindingen bevestigd"
  FileClose $0
  DetailPrint "Klaar. Test de echte knop en sensoren op je iPhone."
SectionEnd
