#!/bin/sh
# Host-side runner: the build.ps1 tests and PSScriptAnalyzer inside the pinned PowerShell image.
# Needs network: the second command runs Install-Module PSScriptAnalyzer from the PowerShell Gallery.
# Usage: tests/launchers/run_pwsh.sh   (engine: DSPICO_ENGINE, else podman, else docker)
set -eu

# mcr.microsoft.com/powershell:lts-ubuntu-22.04 (pwsh 7.4.7, Ubuntu 22.04), pinned 2026-12-09. The
# :latest tag still pointed at 7.4.2, too old for PSScriptAnalyzer (needs >= 7.4.6).
image=mcr.microsoft.com/powershell@sha256:663a172849444279d8e7b50e19977b6e42380eae6856bdc8931ca08e2e03e92a
# Latest PSScriptAnalyzer on 2026-12-09 (installed from the PowerShell Gallery, needs network).
analyzer_version=1.25.0

cd "$(dirname "$0")/../.."

engine=${DSPICO_ENGINE:-}
if [ -z "$engine" ]; then
	if command -v podman >/dev/null 2>&1; then
		engine=podman
	else
		engine=docker
	fi
fi

run() {
	"$engine" run --rm -v "$PWD":/src:ro,Z -w /src "$image" "$@"
}

run pwsh -NoProfile -File tests/launchers/test_build_ps1.ps1

run pwsh -NoProfile -Command "
\$ErrorActionPreference = 'Stop'
Install-Module PSScriptAnalyzer -RequiredVersion $analyzer_version -Scope CurrentUser -Force
\$findings = @(Invoke-ScriptAnalyzer -Path build.ps1 -Severity Warning,Error)
\$findings | Format-Table -AutoSize | Out-String | Write-Host
if (\$findings.Count -gt 0) { exit 1 }
Write-Host 'PSScriptAnalyzer: clean'
"
