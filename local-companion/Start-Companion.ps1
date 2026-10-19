$ErrorActionPreference='Stop'
$root=Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$node=if($env:QQ_COMPANION_NODE){$env:QQ_COMPANION_NODE}else{(Get-Command node -ErrorAction Stop).Source}
New-Item -ItemType Directory -Force -Path "$root\logs" | Out-Null
function Test-LocalPort([int]$port){$client=[System.Net.Sockets.TcpClient]::new();try{$task=$client.ConnectAsync('127.0.0.1',$port);return $task.Wait(500) -and $client.Connected}catch{return $false}finally{$client.Dispose()}}
if(-not (Test-LocalPort 19310)){Start-Process powershell.exe -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File',"$PSScriptRoot\start-agent.ps1") -WindowStyle Hidden}
if(-not (Test-LocalPort 19399)){Start-Process powershell.exe -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File',"$PSScriptRoot\start-napcat.ps1") -WindowStyle Hidden}
if(-not (Test-LocalPort 19398)){Start-Process $node -ArgumentList @("$PSScriptRoot\qr-local.mjs") -WorkingDirectory $root -RedirectStandardOutput "$root\logs\qr.stdout.log" -RedirectStandardError "$root\logs\qr.stderr.log" -WindowStyle Hidden}
Write-Output 'QQ companion startup checked. Console: http://127.0.0.1:19310; Login: http://127.0.0.1:19398'
