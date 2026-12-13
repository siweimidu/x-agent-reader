<#
  Install the x-post-fetch skill into your DSH skills directory.

  Usage:
    pwsh -File .\install.ps1
    pwsh -File .\install.ps1 -SkillsDir "C:\path\to\.dsh\skills"
#>
param(
    [string]$SkillsDir = (Join-Path $env:USERPROFILE ".dsh\skills")
)

$ErrorActionPreference = "Stop"
$src = Join-Path $PSScriptRoot "x-post-fetch"
if (-not (Test-Path $src)) {
    Write-Error "x-post-fetch folder not found next to install.ps1"
    exit 1
}

New-Item -ItemType Directory -Force -Path $SkillsDir | Out-Null
$dst = Join-Path $SkillsDir "x-post-fetch"
if (Test-Path $dst) { Remove-Item $dst -Recurse -Force }
Copy-Item $src $dst -Recurse -Force

Write-Host "Installed x-post-fetch -> $dst"
Write-Host "Run it:  python3 `"$dst\bin\connector\x_thread.py`" `"https://x.com/user/status/123`""
