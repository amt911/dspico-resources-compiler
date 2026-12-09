<#
.SYNOPSIS
Host launcher: builds the DSpico build image and runs the pipeline in it (Windows PowerShell 5.1+ / pwsh).

.DESCRIPTION
  .\build.ps1 [-Engine docker|podman] [-Rebuild] [--] [pipeline args...]
  .\build.ps1 test [pytest args...]
Env: DSPICO_ENGINE, DSPICO_INPUTS (default .\inputs), DSPICO_OUTPUTS (default .\outputs),
     ENABLE_WRFUXXED, ENABLE_NTRBOOT (forwarded when set), DSPICO_SELINUX_PATH (test hook).
Options come first ("-Engine podman" or "-Engine:podman", "-Rebuild" or "-Rebuild:$false"); "--" ends them.
Exit code is the engine's. On Windows PowerShell 5.1 native argument passing mangles embedded double
quotes, empty strings and trailing backslashes, so pipeline/pytest args are escaped (also on pwsh 7.0-7.2) for the Windows
command line first (ConvertTo-WindowsArg); pwsh 7.3+ passes them intact.
#>
$ErrorActionPreference = 'Stop'

function Exit-Launcher([string]$Message, [int]$Code) {
    [Console]::Error.WriteLine("build.ps1: $Message")
    exit $Code
}

function Test-Command([string]$Name) {
    $null -ne (Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue)
}

# Windows PowerShell 5.1 has no $IsWindows and only runs on Windows.
function Test-OnWindows {
    $var = Get-Variable -Name IsWindows -ErrorAction SilentlyContinue
    ($null -eq $var) -or [bool]$var.Value
}

# Escapes one argument for the Windows command line (what 5.1 fails to do when starting a native exe).
function ConvertTo-WindowsArg([string]$Arg) {
    if ($Arg -eq '') { return '""' }
    if ($Arg -notmatch '[\s"]') { return $Arg }
    $escaped = [regex]::Replace($Arg, '(\\*)"', '$1$1\"')
    if ($Arg -match '\s') {
        $escaped = [regex]::Replace($escaped, '(\\+)$', '$1$1')
        return '"' + $escaped + '"'
    }
    $escaped
}

# PowerShell before 7.3 (5.1 and 7.0-7.2) passes native arguments with the legacy, quote-mangling rules.
function Test-NeedsWindowsArgEscaping([int]$Major, [int]$Minor) {
    ($Major -lt 7) -or (($Major -eq 7) -and ($Minor -lt 3))
}

# Arguments for the engine, escaped only where PowerShell would mangle them.
function Format-EngineArg([object[]]$Values) {
    foreach ($v in $Values) {
        if (Test-NeedsWindowsArgEscaping $PSVersionTable.PSVersion.Major $PSVersionTable.PSVersion.Minor) { ConvertTo-WindowsArg ([string]$v) } else { [string]$v }
    }
}

# Directory as an absolute path; relative values resolve against the current location.
function Get-AbsolutePath([string]$Path) {
    if (-not [IO.Path]::IsPathRooted($Path)) {
        $Path = Join-Path (Get-Location).ProviderPath $Path
    }
    [IO.Path]::GetFullPath($Path)
}

# Unix path joins use '/', so the mounts match what build.sh hands the engine.
function Join-Repo([string]$Name) {
    $script:Repo.TrimEnd('/', '\') + [IO.Path]::DirectorySeparatorChar + $Name
}

$Repo = $PSScriptRoot
# Options are parsed by hand (like build.sh): a param() block would bind the first pipeline word
# to -Engine and swallow pytest's -v as -Verbose.
$Engine = $env:DSPICO_ENGINE
$Rebuild = $false
$passArgs = @($args)
while ($passArgs.Count -gt 0) {
    $first = [string]$passArgs[0]
    if ($first -match '^--?engine:?$') {
        # Run from a prompt, "-Engine:docker" arrives as "-Engine:" and "docker"; "-File" splits it as well.
        if ($passArgs.Count -lt 2) { Exit-Launcher '-Engine needs docker or podman' 2 }
        $Engine = [string]$passArgs[1]
        $passArgs = @($passArgs | Select-Object -Skip 2)
    }
    elseif ($first -match '^--?rebuild(:?)$') {
        # "-Rebuild:$false" arrives as "-Rebuild:" and a [bool]; a literal word "True" is never a value.
        $Rebuild = $true
        $skip = 1
        if (($passArgs.Count -ge 2) -and ($passArgs[1] -is [bool])) {
            $Rebuild = $passArgs[1]
            $skip = 2
        }
        $passArgs = @($passArgs | Select-Object -Skip $skip)
    }
    elseif ($first -eq '--') {
        $passArgs = @($passArgs | Select-Object -Skip 1)
        break
    }
    else { break }
}

if ($Engine) {
    if (-not (Test-Command $Engine)) { Exit-Launcher "requested engine '$Engine' not found in PATH" 2 }
}
elseif (Test-Command 'docker') { $Engine = 'docker' }
elseif (Test-Command 'podman') { $Engine = 'podman' }
else {
    Exit-Launcher ("no container engine found. Install one of:`n" +
        "  Docker: https://docs.docker.com/get-docker/`n" +
        "  Podman: https://podman.io/docs/installation") 2
}

# A "docker" that is really the podman shim must get podman behaviour.
$isPodman = $Engine -like '*podman*'
if (-not $isPodman) {
    # 5.1 turns a native command's stderr into a terminating error under 'Stop' (the podman shim prints some).
    $ErrorActionPreference = 'Continue'
    $banner = (& $Engine --version 2>&1 | Out-String).ToLowerInvariant()
    $ErrorActionPreference = 'Stop'
    $isPodman = $banner.Contains('podman')
}

$initFile = Join-Path (Join-Path $Repo 'dspico_build') '__init__.py'
$versionMatch = Select-String -Path $initFile -Pattern '^__version__ = "(.*)"$' | Select-Object -First 1
if (-not $versionMatch) { Exit-Launcher 'cannot read the version from dspico_build/__init__.py' 1 }
$Image = 'dspico-compiler:' + $versionMatch.Matches[0].Groups[1].Value

if ($passArgs.Count -gt 0 -and $passArgs[0] -eq 'test') {
    $pytestArgs = @(Format-EngineArg @($passArgs | Select-Object -Skip 1))
    & $Engine build --target test -t dspico-test $Repo
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $Engine run --rm dspico-test python3 -m pytest @pytestArgs
    exit $LASTEXITCODE
}

# Always build: the layer cache makes it a near no-op, and it keeps the baked-in code in step
# with the bind-mounted lock after a git pull.
if ($Rebuild) {
    & $Engine build --no-cache -t $Image $Repo
}
else {
    [Console]::Error.WriteLine("build.ps1: updating image $Image (use -Rebuild for a full rebuild)")
    & $Engine build -q -t $Image $Repo | Out-Null
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$inputsRaw = $env:DSPICO_INPUTS
if (-not $inputsRaw) { $inputsRaw = Join-Repo 'inputs' }
$inputs = Get-AbsolutePath $inputsRaw
if (-not (Test-Path -LiteralPath $inputs -PathType Container)) {
    Exit-Launcher "inputs directory not found: $inputs" 1
}
$outputsRaw = $env:DSPICO_OUTPUTS
if (-not $outputsRaw) { $outputsRaw = Join-Repo 'outputs' }
$outputs = Get-AbsolutePath $outputsRaw
New-Item -ItemType Directory -Force -Path $outputs | Out-Null

$selinux = $env:DSPICO_SELINUX_PATH
if (-not $selinux) { $selinux = '/sys/fs/selinux' }
$relabel = ''
$lockRelabel = ''
if ($isPodman -and (Test-Path -LiteralPath $selinux)) {
    $relabel = 'Z' # private label: only this container sees the user's inputs/outputs
    $lockRelabel = 'z' # shared label: the repo file is mounted by other containers too
}

$lockMode = 'ro'
if ($passArgs.Count -gt 0 -and $passArgs[0] -eq 'update-lock') { $lockMode = 'rw' }

$inputsMount = "${inputs}:/inputs:ro"
$outputsMount = "${outputs}:/outputs"
if ($relabel) {
    $inputsMount += ",$relabel"
    $outputsMount += ":$relabel"
}
$lockMount = (Join-Repo 'components.lock.json') + ":/opt/dspico/components.lock.json:$lockMode"
if ($lockRelabel) { $lockMount += ",$lockRelabel" }

$runArgs = New-Object System.Collections.Generic.List[string]
$runArgs.Add('run')
$runArgs.Add('--rm')
$runArgs.Add('--init') # tini is PID 1 and forwards SIGTERM (docker stop, Ctrl-C), so the pipeline cleans up
if (-not [Console]::IsInputRedirected -and -not [Console]::IsOutputRedirected) { $runArgs.Add('-it') }

# One "docker info --format" answer, or $null when the engine does not give one.
function Get-EngineInfo([string]$Format) {
    $saved = $ErrorActionPreference
    $ErrorActionPreference = 'Continue' # 5.1 turns a native command's stderr into a terminating error
    try {
        $text = (& $Engine info --format $Format 2>$null | Out-String).Trim()
        if ($LASTEXITCODE -ne 0) { return $null }
        return $text
    }
    finally { $ErrorActionPreference = $saved }
}

# Windows (Docker Desktop's VM maps ownership itself) never gets a user flag. On Linux and WSL the
# engine decides, not the kernel (WSL can run Docker Desktop or a native docker-ce): Docker Desktop
# maps ownership itself and rootless docker's container root is the host user, so both get no
# --user; any other engine runs as root unless told otherwise.
$onWindows = Test-OnWindows
if ($isPodman) {
    $runArgs.Add('--userns=keep-id')
}
elseif (-not $onWindows -and (Test-Command 'uname')) {
    $hostOs = (& uname -s).Trim()
    $release = (& uname -r).Trim().ToLowerInvariant()
    if ($hostOs -eq 'Linux') {
        $engineOs = Get-EngineInfo '{{.OperatingSystem}}'
        $engineSec = Get-EngineInfo '{{.SecurityOptions}}'
        if (($null -ne $engineOs) -and ($null -ne $engineSec)) {
            $mapsItself = "$engineOs $engineSec" -match 'Docker Desktop|rootless'
        }
        else {
            # "docker info" failed: fall back to the kernel rule (WSL is assumed to be Docker Desktop).
            $mapsItself = $release.Contains('microsoft')
        }
        if (-not $mapsItself) {
            $runArgs.Add('--user')
            $runArgs.Add("$(& id -u):$(& id -g)")
        }
    }
}
$runArgs.Add('-v'); $runArgs.Add($inputsMount)
$runArgs.Add('-v'); $runArgs.Add($outputsMount)
$runArgs.Add('-v'); $runArgs.Add('dspico-cache:/cache')
$runArgs.Add('-v'); $runArgs.Add($lockMount)
foreach ($name in 'ENABLE_WRFUXXED', 'ENABLE_NTRBOOT') {
    $value = [Environment]::GetEnvironmentVariable($name)
    if ($null -ne $value) { $runArgs.Add('-e'); $runArgs.Add("$name=$value") }
}
$runArgs.Add($Image)
foreach ($a in @(Format-EngineArg $passArgs)) { $runArgs.Add($a) }

& $Engine @runArgs
exit $LASTEXITCODE
