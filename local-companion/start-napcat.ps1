$ErrorActionPreference='Stop'
$root=Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$env:NAPCAT_WORKDIR="$root\napcat-local"
$env:NAPCAT_USER_DATA_DIR="$root\napcat-local\qq-user"
Set-Location "$root\qq-agent\napcat\shell"
& "$root\qq-agent\napcat\shell\node.exe" "$root\qq-agent\napcat\shell\index.js" 1>> "$root\logs\napcat.stdout.log" 2>> "$root\logs\napcat.stderr.log"
