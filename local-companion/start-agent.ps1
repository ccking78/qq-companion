$ErrorActionPreference='Stop'
$root=Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$node=if($env:QQ_COMPANION_NODE){$env:QQ_COMPANION_NODE}else{(Get-Command node -ErrorAction Stop).Source}
$env:QQ_AGENT_DATA_DIR="$root\data-local"
Set-Location "$root\qq-agent"
& $node "$root\qq-agent\start-local.mjs" 1>> "$root\logs\agent.stdout.log" 2>> "$root\logs\agent.stderr.log"
