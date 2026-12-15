<#
  Install the x-agent-reader skills into your DSH skills directory.

  Installs:
    - skills\x-agent-reader  -> x-agent-reader skill (x-reader superset)
    - x-post-fetch           -> x-post-fetch skill (x_thread engine)

  Usage:
    pwsh -File .\install.ps1
    pwsh -File .\install.ps1 -SkillsDir "C:\path\to\.dsh\skills"
#>
param(
    [string]$SkillsDir = (Join-Path $env:USERPROFILE ".dsh\skills")
)

$ErrorActionPreference = "Stop"
$pairs = @(
    @{ Src = (Join-Path $PSScriptRoot "skills\x-agent-reader"); Dst = "x-agent-reader" },
    @{ Src = (Join-Path $PSScriptRoot "x-post-fetch");           Dst = "x-post-fetch" }
)

New-Item -ItemType Directory -Force -Path $SkillsDir | Out-Null

foreach ($p in $pairs) {
    if (-not (Test-Path $p.Src)) {
        Write-Error "skill folder not found: $($p.Src)"
        exit 1
    }
    $dst = Join-Path $SkillsDir $p.Dst
    if (Test-Path $dst) { Remove-Item $dst -Recurse -Force }
    Copy-Item $p.Src $dst -Recurse -Force
    Write-Host "Installed $($p.Dst) -> $dst"
}

Write-Host "CLI:  pip install `"x-agent-reader @ git+https://github.com/siweimidu/x-agent-reader.git`""
Write-Host "Then: x-agent-reader doctor; x-agent-reader thread <x-status-url> --json"
