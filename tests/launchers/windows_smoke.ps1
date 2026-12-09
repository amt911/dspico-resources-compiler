# Windows smoke: build.ps1 against a fake docker.cmd that records its arguments.
# Run by CI under both pwsh 7.x and Windows PowerShell 5.1 (needs RUNNER_TEMP).
$ErrorActionPreference = 'Stop'
# Fresh directory per run: the pwsh and 5.1 steps must not share docker.log.
$tmp = Join-Path $env:RUNNER_TEMP ('smoke-' + $PSVersionTable.PSVersion.Major)
if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
$bin = Join-Path $tmp 'bin'
New-Item -ItemType Directory -Force -Path $bin, (Join-Path $tmp 'in') | Out-Null
$log = Join-Path $tmp 'docker.log'
Set-Content -Path (Join-Path $bin 'docker.cmd') -Value @(
  '@echo off',
  'echo %*>>"%FAKE_DOCKER_LOG%"',
  'exit /b 0'
)
$env:FAKE_DOCKER_LOG = $log
$env:DSPICO_INPUTS = Join-Path $tmp 'in'
$env:DSPICO_OUTPUTS = Join-Path $tmp 'out'
$env:PATH = "$bin;$env:PATH"
& ./build.ps1 verify-inputs
if ($LASTEXITCODE -ne 0) { throw "build.ps1 exited $LASTEXITCODE" }
$lines = Get-Content $log
$lines
$run = @($lines | Where-Object { $_ -match '^run ' })
if ($run.Count -ne 1) { throw "expected one 'run' line, got $($run.Count)" }
if ($run[0] -notmatch 'dspico-compiler:') { throw 'run line lacks the image' }
if ($run[0] -notmatch '/inputs:ro') { throw 'run line lacks the read-only /inputs mount' }
