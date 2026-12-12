Unicode true
!include "MUI2.nsh"
!include "nsDialogs.nsh"
!include "LogicLib.nsh"
Name "LCP Werklaptop-beheer 2.1"
OutFile "../LCP-Werklaptop-Beheer-v2.1.exe"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ShowInstDetails show
BrandingText "LCP Knop | Dalton"
VIProductVersion "2.1.0.0"
VIAddVersionKey "ProductName" "LCP Zigbee-overdracht"
VIAddVersionKey "FileDescription" "Overdracht van het bestaande Zigbee-netwerk"
VIAddVersionKey "FileVersion" "2.1.0.0"
VIAddVersionKey "LegalCopyright" "LCP Knop"
Var Dest
Var DestInput
Var Result
Var Mode
Var PauseRadio
Var ResumeRadio
!define MUI_WELCOMEPAGE_TITLE "LCP veilig overzetten of herstellen"
!define MUI_WELCOMEPAGE_TEXT "Maak een gecontroleerde overdracht en pauzeer alleen de oude LCP-ontvanger, of herstel de oorspronkelijke opstartinstellingen. De Zigbee-configuratie en inloggegevens blijven staan. Gebruik hetzelfde Windows-account als LCP.$\r$\n$\r$\nDe back-up bevat vertrouwelijke Zigbee-netwerkgegevens. Bewaar deze op een prive USB-stick. Gebruik de originele Sonoff-ontvanger op slechts een computer tegelijk."
!define MUI_FINISHPAGE_TITLE "LCP-beheer voltooid"
!define MUI_FINISHPAGE_TEXT "De gekozen handeling is afgerond. Bij overdracht: verplaats de dongle naar de HP en start LCP-MiniPC-Setup-v2.1.exe met de ZIP. Bij herstel: test de originele knop en de iPhone-meldingen.$\r$\n$\r$\nDe oude LCP-bestanden zijn niet verwijderd."
!insertmacro MUI_PAGE_WELCOME
Page custom ModePage ModeLeave
Page custom DestinationPage DestinationLeave
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_LANGUAGE "Dutch"
Function .onInit
  SetShellVarContext current
  StrCpy $Dest ""
  IfFileExists "$LOCALAPPDATA\LCP\Werklaptop\private\data\configuration.yaml" +3
    MessageBox MB_ICONSTOP "De bestaande LCP Werklaptop-installatie is niet gevonden. Open dit programma onder hetzelfde Windows-account waarop LCP nu draait."
    Abort
FunctionEnd
Function ModePage
  !insertmacro MUI_HEADER_TEXT "Kies de handeling" "De oude LCP-installatie blijft bewaard."
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateRadioButton} 0 10u 100% 30u "Overdracht maken en de oude LCP-ontvanger pauzeren"
  Pop $PauseRadio
  ${NSD_CreateRadioButton} 0 52u 100% 30u "Oude LCP-ontvanger herstellen (dongle eerst terugplaatsen)"
  Pop $ResumeRadio
  ${NSD_Check} $PauseRadio
  nsDialogs::Show
FunctionEnd
Function ModeLeave
  ${NSD_GetState} $ResumeRadio $0
  StrCpy $Mode "pause"
  ${If} $0 == ${BST_CHECKED}
    MessageBox MB_YESNO|MB_DEFBUTTON2 "Is de HP-ontvanger gestopt en de originele Sonoff-dongle terug op deze laptop? Er mag maar een ontvanger actief zijn." IDYES +2
    Abort
    StrCpy $Mode "resume"
  ${EndIf}
FunctionEnd
Function Browse
  nsDialogs::SelectFileDialog save "$Dest" "ZIP-bestand (*.zip)|*.zip"
  Pop $0
  ${If} $0 != "error"
    StrCpy $Dest $0
    ${NSD_SetText} $DestInput $0
  ${EndIf}
FunctionEnd
Function DestinationPage
  ${If} $Mode == "resume"
    Abort
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "Overdracht opslaan" "Kies een prive locatie, bij voorkeur een eigen USB-stick."
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateLabel} 0 0 100% 22u "De export bevat geen Supabase- of LCP-wachtwoord. Wel vertrouwelijke Zigbee-netwerkgegevens: deel of upload de ZIP niet."
  Pop $0
  ${NSD_CreateFileRequest} 0 32u 79% 14u "$Dest"
  Pop $DestInput
  ${NSD_CreateBrowseButton} 81% 32u 19% 14u "Bladeren..."
  Pop $0
  ${NSD_OnClick} $0 Browse
  ${NSD_CreateLabel} 0 60u 100% 38u "Kies een nieuwe bestandsnaam. Er worden geen bestanden overschreven. Als de live Zigbee-database tijdens de export verandert, wordt gecontroleerd opnieuw gekopieerd of stopt de export."
  Pop $0
  nsDialogs::Show
FunctionEnd
Function DestinationLeave
  ${NSD_GetText} $DestInput $Dest
  ${If} $Dest == ""
    MessageBox MB_ICONEXCLAMATION "Kies eerst een locatie voor het ZIP-bestand."
    Abort
  ${EndIf}
  IfFileExists "$Dest" 0 +3
    MessageBox MB_ICONEXCLAMATION "Dit bestand bestaat al. Kies een nieuwe naam."
    Abort
FunctionEnd
Section "Overdracht"
  InitPluginsDir
  SetOutPath "$PLUGINSDIR\runtime"
  File /r "export-runtime\*.*"
  SetOutPath "$PLUGINSDIR\support"
  File "payload\support\migration.py"
  File "payload\support\pause_old.py"
  ${If} $Mode == "resume"
    nsExec::ExecToLog /TIMEOUT=80000 '"$PLUGINSDIR\runtime\python.exe" "$PLUGINSDIR\support\pause_old.py" resume'
    Pop $Result
    ${If} $Result != "0"
      MessageBox MB_ICONSTOP "Herstel niet bevestigd. Bekijk de details. Verander geen Windows-beleid."
      Abort
    ${EndIf}
    Goto done
  ${EndIf}
  DetailPrint "Bestaande Zigbee-bestanden lezen en de ZIP controleren..."
  nsExec::ExecToLog /TIMEOUT=60000 '"$PLUGINSDIR\runtime\python.exe" "$PLUGINSDIR\support\migration.py" export "$Dest"'
  Pop $Result
  ${If} $Result != "0"
    MessageBox MB_ICONSTOP "De overdracht is niet voltooid. Open de details voor de melding. Er zijn geen bestanden op de werklaptop aangepast."
    Abort
  ${EndIf}
  DetailPrint "Back-up gecontroleerd. Alleen de oude LCP-ontvanger pauzeren..."
  nsExec::ExecToLog /TIMEOUT=80000 '"$PLUGINSDIR\runtime\python.exe" "$PLUGINSDIR\support\pause_old.py" pause'
  Pop $Result
  ${If} $Result != "0"
    MessageBox MB_ICONSTOP "De ZIP is goed opgeslagen, maar pauzeren is niet bevestigd. Verplaats de dongle nog niet. Open desgewenst deze wizard opnieuw en kies Herstellen. Vraag hulp als Windows-beleid dit verhindert."
    Abort
  ${EndIf}
  DetailPrint "Overdracht en pauze bevestigd. Verplaats nu de originele dongle."
  done:
SectionEnd
