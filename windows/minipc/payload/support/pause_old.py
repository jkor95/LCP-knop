"""Reversible pause of the current user's existing LCP receiver, not Windows policy."""
import os, subprocess, sys
from pathlib import Path

SCRIPT = r"""
$ErrorActionPreference='Stop'
$root=Join-Path $env:LOCALAPPDATA 'LCP\Werklaptop'
$runner=Join-Path $root 'support\run.mjs'
$node=Join-Path $root 'node-v24.22.0-win-x64\node.exe'
$startup=Join-Path ([Environment]::GetFolderPath('Startup')) 'LCP Werklaptop.lnk'
$backup=Join-Path $root 'LCP-paused-startup.lnk'
$journal=Join-Path $root 'LCP-transfer-pause.json'
$taskname='LCP Werklaptop Watchdog'
if (!(Test-Path -LiteralPath $runner) -or !(Test-Path -LiteralPath $node)) {throw 'LCP installatie niet herkend'}
function Receivers {
  @(Get-CimInstance Win32_Process -Filter "Name='node.exe'" | Where-Object {
    $_.ExecutablePath -ieq $node -and $_.CommandLine -and $_.CommandLine.IndexOf($runner,[StringComparison]::OrdinalIgnoreCase) -ge 0
  })
}
function Watchdog {
  $tasks=@(Get-ScheduledTask -ErrorAction Stop | Where-Object {$_.TaskName -eq $taskname})
  if ($tasks.Count -gt 1) {throw 'Meer dan een LCP watchdog; beheer niet gewijzigd'}
  if ($tasks.Count -eq 1) {
    $t=$tasks[0]
    $actions=@($t.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments)" })
    if ($actions.Count -ne 1 -or $actions[0].IndexOf((Join-Path $root 'LCP-watchdog.ps1'),[StringComparison]::OrdinalIgnoreCase) -lt 0) {throw 'Watchdog verwijst niet aantoonbaar naar deze LCP installatie'}
    return $t
  }
}
function CheckLink($path) {
  $w=New-Object -ComObject WScript.Shell
  $s=$w.CreateShortcut($path)
  $target=$s.TargetPath
  $args=$s.Arguments
  if ($target -ieq (Join-Path $root '2-START-LCP.cmd')) {return}
  if (([IO.Path]::GetFileName($target) -ieq 'wscript.exe' -or [IO.Path]::GetFileName($target) -ieq 'cscript.exe') -and $args.IndexOf((Join-Path $root 'LCP-background.vbs'),[StringComparison]::OrdinalIgnoreCase) -ge 0) {return}
  if ($target -ieq (Join-Path $root 'LCP-background.vbs')) {return}
  throw 'Opstartsnelkoppeling verwijst niet naar deze LCP installatie'
}
if ($env:LCP_TRANSFER_ACTION -eq 'resume') {
  if (!(Test-Path -LiteralPath $journal)) {throw 'Geen eerdere pauze gevonden; niets gewijzigd'}
  $j=Get-Content -LiteralPath $journal -Raw | ConvertFrom-Json
  $t=Watchdog
  if ($j.task -and (!$t -or $t.TaskPath -ne $j.path)) {throw 'Oorspronkelijke watchdog niet gevonden'}
  if ($j.link) {
    if (Test-Path -LiteralPath $backup) {
      CheckLink $backup
      if (Test-Path -LiteralPath $startup) {throw 'Opstartsnelkoppeling bestaat al; niets overschreven'}
      Move-Item -LiteralPath $backup -Destination $startup
    } elseif (Test-Path -LiteralPath $startup) {CheckLink $startup}
    else {throw 'Oorspronkelijke opstartsnelkoppeling ontbreekt'}
  }
  if ($j.task -and $j.enabled) {Enable-ScheduledTask -TaskName $taskname -TaskPath $j.path | Out-Null}
  if (!(Receivers)) {
    if ($j.task -and $j.enabled) {Start-ScheduledTask -TaskName $taskname -TaskPath $j.path}
    elseif (Test-Path -LiteralPath $startup) {Start-Process -FilePath $startup}
    elseif (Test-Path -LiteralPath (Join-Path $root '2-START-LCP.cmd')) {Start-Process -FilePath (Join-Path $root '2-START-LCP.cmd')}
    else {throw 'Geen oorspronkelijke starter gevonden'}
  }
  Remove-Item -LiteralPath $journal
  Write-Output 'OORSPRONKELIJKE OPSTART HERSTELD; test de echte LCP-oproep'
  exit 0
}
if ($env:LCP_TRANSFER_ACTION -ne 'pause') {throw 'Ongeldige handeling'}
if (Test-Path -LiteralPath $journal) {throw 'Pauzejournaal bestaat al; herstel eerst de oude installatie of controleer de pauze'}
if (Test-Path -LiteralPath $backup) {throw 'Opstartbackup bestaat al; niets overschreven'}
$t=Watchdog
$link=Test-Path -LiteralPath $startup
if ($link) {CheckLink $startup}
$running=@(Receivers)
# Journal comes first so partial changes are always reversible.
$j=@{link=$link;task=($null -ne $t);path=if($t){$t.TaskPath}else{''};enabled=if($t){$t.State -ne 'Disabled'}else{$false}}
$j | ConvertTo-Json | Set-Content -LiteralPath $journal -Encoding UTF8
if ($t -and $j.enabled) {Disable-ScheduledTask -TaskName $taskname -TaskPath $t.TaskPath | Out-Null}
if ($t) {Stop-ScheduledTask -TaskName $taskname -TaskPath $t.TaskPath -ErrorAction SilentlyContinue}
if ($link) {Move-Item -LiteralPath $startup -Destination $backup}
# Stop only processes whose exact binary AND script are this installation.
foreach ($p in @(Receivers)) {
  & "$env:SystemRoot\System32\taskkill.exe" /PID $p.ProcessId /T /F | Out-Null
  if ($LASTEXITCODE -ne 0 -and (Receivers)) {throw 'LCP proces kon niet worden gestopt'}
}
Start-Sleep -Seconds 3
if ((Receivers) -or (Test-Path -LiteralPath $startup)) {throw 'Oude LCP-ontvanger nog actief; pauze niet bevestigd'}
$t=Watchdog
if ($t -and $t.State -ne 'Disabled') {throw 'Watchdog nog actief; pauze niet bevestigd'}
Write-Output 'LCP PAUZE BEVESTIGD; oude netwerkbestanden blijven behouden'
"""
def main():
    if os.name != "nt" or len(sys.argv)!=2 or sys.argv[1] not in ("pause","resume"):
        return 1
    env=dict(os.environ,LCP_TRANSFER_ACTION=sys.argv[1])
    ps=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    return subprocess.run([str(ps),"-NoLogo","-NoProfile","-NonInteractive","-Command",SCRIPT],env=env,timeout=60).returncode
if __name__=="__main__":
    try: raise SystemExit(main())
    except Exception:
        print("Handeling niet bevestigd. Gebruik Herstellen indien een pauze is begonnen.")
        raise SystemExit(1)
