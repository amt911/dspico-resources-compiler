# build.ps1 against the sh fake-engine (no real engine exists in the pwsh test container).
# Plain script, no Pester: every Test-* function throws on failure. Run with
#   pwsh -NoProfile -File tests/launchers/test_build_ps1.ps1
# Needs Linux/macOS pwsh (the fake engine is a shell script); run_pwsh.sh does that in a container.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..' '..')).ProviderPath
$BuildPs1 = Join-Path $Repo 'build.ps1'
$FakeEngine = Join-Path $PSScriptRoot 'fake-engine'
$Pwsh = Join-Path $PSHOME 'pwsh'
$Image = 'dspico-compiler:2.0.0'
$SystemPath = '/usr/bin:/bin'

function Assert-True($Condition, $Message) {
    if (-not $Condition) { throw $Message }
}

function Assert-Equal($Actual, $Expected, $What) {
    $a = @($Actual) -join '|'
    $e = @($Expected) -join '|'
    if ($a -ne $e) { throw "$What : expected [$e] got [$a]" }
}

function New-Launcher([string[]]$Engines = @('docker')) {
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ('dspico-ps1-' + [guid]::NewGuid().ToString('N'))
    $bin = Join-Path $tmp 'bin'
    New-Item -ItemType Directory -Path $bin | Out-Null
    foreach ($name in $Engines) {
        Copy-Item $FakeEngine (Join-Path $bin $name)
        & chmod +x (Join-Path $bin $name)
    }
    $inputs = Join-Path $tmp 'in'
    New-Item -ItemType Directory -Path $inputs | Out-Null
    [pscustomobject]@{
        Tmp = $tmp; Bin = $bin; Log = Join-Path $tmp 'calls.log'
        Inputs = $inputs; Outputs = Join-Path $tmp 'out'
    }
}

function Set-FakeUname($L, [string]$System, [string]$Release) {
    $path = Join-Path $L.Bin 'uname'
    Set-Content -Path $path -Value "#!/bin/sh`ncase `"`$1`" in -r) echo $Release;; *) echo $System;; esac`n"
    & chmod +x $path
}

# Runs build.ps1 in a child pwsh with a controlled environment; returns rc, output and the
# engine calls the fake logged (each call: @(name, arg1, arg2, ...)).
function Invoke-Launcher($L, [string[]]$Arguments = @(), [hashtable]$Env = @{}, [string]$Cwd = $null, [string]$Script = $BuildPs1, [string]$InProc = '') {
    $vars = @{
        PATH = "$($L.Bin):$SystemPath"; FAKE_LOG = $L.Log
        DSPICO_INPUTS = $L.Inputs; DSPICO_OUTPUTS = $L.Outputs
    }
    foreach ($k in $Env.Keys) { $vars[$k] = $Env[$k] }
    $names = @($vars.Keys) + @('DSPICO_ENGINE', 'DSPICO_SELINUX_PATH', 'ENABLE_WRFUXXED', 'ENABLE_NTRBOOT', 'FAKE_RC', 'FAKE_BUILD_RC', 'FAKE_VERSION', 'FAKE_INFO_OS', 'FAKE_INFO_SEC', 'FAKE_INFO_RC') | Select-Object -Unique
    $saved = @{}
    foreach ($n in $names) { $saved[$n] = [Environment]::GetEnvironmentVariable($n) }
    Push-Location $(if ($Cwd) { $Cwd } else { $L.Tmp })
    try {
        foreach ($n in $names) { [Environment]::SetEnvironmentVariable($n, $null) }
        foreach ($k in $vars.Keys) { [Environment]::SetEnvironmentVariable($k, $vars[$k]) }
        if ($InProc) { $out = & $Pwsh -NoProfile -Command $InProc 2>&1 | Out-String }
        else { $out = & $Pwsh -NoProfile -File $Script @Arguments 2>&1 | Out-String }
        $rc = $LASTEXITCODE
    }
    finally {
        Pop-Location
        foreach ($n in $names) { [Environment]::SetEnvironmentVariable($n, $saved[$n]) }
    }
    $calls = New-Object System.Collections.Generic.List[object]
    if (Test-Path $L.Log) {
        foreach ($line in Get-Content $L.Log) {
            if ($line.StartsWith('CALL ')) { $calls.Add((New-Object System.Collections.Generic.List[string])) ; $calls[$calls.Count - 1].Add($line.Substring(5)) }
            else { $calls[$calls.Count - 1].Add($line) }
        }
    }
    [pscustomobject]@{ Rc = $rc; Out = $out; Calls = $calls }
}

function Get-Call($R, [string]$Sub) {
    $found = @($R.Calls | Where-Object { $_.Count -ge 2 -and $_[1] -eq $Sub })
    Assert-Equal $found.Count 1 "number of '$Sub' calls ($($R.Calls.Count) calls total)"
    , @($found[0])
}

function Test-Call($R, [string]$Sub) {
    @($R.Calls | Where-Object { $_.Count -ge 2 -and $_[1] -eq $Sub }).Count -gt 0
}

function Remove-Launcher($L) { Remove-Item -Recurse -Force $L.Tmp }

function Test-NoEngineExits2 {
    $l = New-Launcher @()
    $r = Invoke-Launcher $l @('--', 'verify-inputs') @{ PATH = $l.Bin }
    Assert-Equal $r.Rc 2 'exit code'
    Assert-True ($r.Out -match 'https://docs.docker.com/get-docker/') 'docker url missing'
    Assert-True ($r.Out -match 'https://podman.io/docs/installation') 'podman url missing'
    Remove-Launcher $l
}

function Test-RequestedEngineMissingExits2 {
    $l = New-Launcher
    $r = Invoke-Launcher $l @('-Engine', 'podman', '--', 'verify-inputs')
    Assert-Equal $r.Rc 2 'exit code'
    Assert-True ($r.Out -match 'podman') 'message must name the engine'
    Remove-Launcher $l
}

function Test-PrefersDocker {
    $l = New-Launcher @('docker', 'podman')
    $r = Invoke-Launcher $l @('--', 'verify-inputs')
    Assert-Equal $r.Rc 0 'exit code'
    Assert-Equal ($r.Calls | ForEach-Object { $_[0] } | Select-Object -Unique) 'docker' 'engines used'
    Remove-Launcher $l
}

function Test-FallsBackToPodman {
    $l = New-Launcher @('podman')
    $r = Invoke-Launcher $l @('--', 'verify-inputs')
    Assert-Equal ($r.Calls | ForEach-Object { $_[0] } | Select-Object -Unique) 'podman' 'engines used'
    Remove-Launcher $l
}

function Test-EngineFlagOverrides {
    $l = New-Launcher @('docker', 'podman')
    $r = Invoke-Launcher $l @('-Engine', 'podman', '--', 'verify-inputs')
    Assert-Equal ($r.Calls | ForEach-Object { $_[0] } | Select-Object -Unique) 'podman' 'engines used'
    Remove-Launcher $l
}

function Test-EngineEnvOverridesDefaultAndFlagOverridesEnv {
    $l = New-Launcher @('docker', 'podman')
    $r = Invoke-Launcher $l @('--', 'x') @{ DSPICO_ENGINE = 'podman' }
    Assert-Equal ($r.Calls | ForEach-Object { $_[0] } | Select-Object -Unique) 'podman' 'env engine'
    Remove-Item $l.Log
    $r = Invoke-Launcher $l @('-Engine', 'docker', '--', 'x') @{ DSPICO_ENGINE = 'podman' }
    Assert-Equal ($r.Calls | ForEach-Object { $_[0] } | Select-Object -Unique) 'docker' 'flag beats env'
    Remove-Launcher $l
}

function Test-DockerShimThatIsPodmanUsesKeepId {
    $l = New-Launcher
    $r = Invoke-Launcher $l @('--', 'verify-inputs') @{ FAKE_VERSION = "Emulate Docker CLI using podman.`npodman version 6.2.1" }
    $run = Get-Call $r 'run'
    Assert-True ($run -contains '--userns=keep-id') 'keep-id missing'
    Assert-True (-not ($run -contains '--user')) '--user must be absent'
    Remove-Launcher $l
}

function Test-RealDockerOnLinuxMapsUser {
    $l = New-Launcher
    $run = Get-Call (Invoke-Launcher $l @('--', 'verify-inputs')) 'run'
    $uid = (& id -u); $gid = (& id -g)
    Assert-Equal $run[([array]::IndexOf($run, '--user') + 1)] "${uid}:${gid}" '--user value'
    Assert-True (-not ($run -contains '--userns=keep-id')) 'keep-id must be absent'
    Remove-Launcher $l
}

function Test-PodmanBinaryUsesKeepId {
    $l = New-Launcher @('podman')
    $run = Get-Call (Invoke-Launcher $l @('--', 'verify-inputs')) 'run'
    Assert-True ($run -contains '--userns=keep-id') 'keep-id missing'
    Assert-True (-not ($run -contains '--user')) '--user must be absent'
    Remove-Launcher $l
}

function Test-MacosDockerSetsNoUserFlag {
    $l = New-Launcher
    Set-FakeUname $l 'Darwin' '23.0.0'
    $run = Get-Call (Invoke-Launcher $l @('--', 'verify-inputs')) 'run'
    Assert-True (-not ($run -contains '--user')) '--user must be absent'
    Assert-True (-not ($run -contains '--userns=keep-id')) 'keep-id must be absent'
    Remove-Launcher $l
}

function Test-WslDockerDesktopSetsNoUserFlag {
    $l = New-Launcher
    Set-FakeUname $l 'Linux' '5.15.90.1-microsoft-standard-WSL2'
    $run = Get-Call (Invoke-Launcher $l @('--', 'verify-inputs') @{ FAKE_INFO_OS = 'Docker Desktop' }) 'run'
    Assert-True (-not ($run -contains '--user')) '--user must be absent'
    Remove-Launcher $l
}

function Test-WslNativeDockerCeMapsUser {
    $l = New-Launcher
    Set-FakeUname $l 'Linux' '5.15.90.1-microsoft-standard-WSL2'
    $run = Get-Call (Invoke-Launcher $l @('--', 'verify-inputs') @{ FAKE_INFO_OS = 'Ubuntu 22.04.4 LTS' }) 'run'
    $uid = (& id -u); $gid = (& id -g)
    Assert-Equal $run[([array]::IndexOf($run, '--user') + 1)] "${uid}:${gid}" '--user value'
    Remove-Launcher $l
}

function Test-DockerDesktopEngineOnLinuxSetsNoUserFlag {
    $l = New-Launcher
    $run = Get-Call (Invoke-Launcher $l @('--', 'verify-inputs') @{ FAKE_INFO_OS = 'Docker Desktop' }) 'run'
    Assert-True (-not ($run -contains '--user')) '--user must be absent'
    Remove-Launcher $l
}

function Test-RootlessDockerSetsNoUserFlag {
    foreach ($kernel in '6.1.0', '5.15.90.1-microsoft-standard-WSL2') {
        $l = New-Launcher
        Set-FakeUname $l 'Linux' $kernel
        $run = Get-Call (Invoke-Launcher $l @('--', 'verify-inputs') @{ FAKE_INFO_SEC = '[name=seccomp,profile=builtin name=rootless]' }) 'run'
        Assert-True (-not ($run -contains '--user')) "--user must be absent on $kernel"
        Remove-Launcher $l
    }
}

function Test-EngineIsAskedForItsOsAndSecurityOptions {
    $l = New-Launcher
    $r = Invoke-Launcher $l @('--', 'verify-inputs')
    $asked = @($r.Calls | Where-Object { $_.Count -ge 2 -and $_[1] -eq 'info' } | ForEach-Object { $_ -join ' ' })
    Assert-True (@($asked | Where-Object { $_ -match 'OperatingSystem' }).Count -gt 0) 'OperatingSystem not asked'
    Assert-True (@($asked | Where-Object { $_ -match 'SecurityOptions' }).Count -gt 0) 'SecurityOptions not asked'
    Remove-Launcher $l
}

function Test-InfoFailureFallsBackToTheKernelRule {
    $l = New-Launcher
    Set-FakeUname $l 'Linux' '6.1.0'
    $run = Get-Call (Invoke-Launcher $l @('--', 'verify-inputs') @{ FAKE_INFO_RC = '1' }) 'run'
    Assert-True ($run -contains '--user') '--user expected on a plain Linux kernel'
    Remove-Launcher $l
    $l = New-Launcher
    Set-FakeUname $l 'Linux' '5.15.90.1-microsoft-standard-WSL2'
    $run = Get-Call (Invoke-Launcher $l @('--', 'verify-inputs') @{ FAKE_INFO_RC = '1' }) 'run'
    Assert-True (-not ($run -contains '--user')) '--user must be absent on WSL when info fails'
    Remove-Launcher $l
}

function Test-RunUsesInitSoSigtermReachesThePipeline {
    $l = New-Launcher
    Assert-True ((Get-Call (Invoke-Launcher $l @('--', 'build')) 'run') -contains '--init') '--init missing'
    Remove-Launcher $l
    $l = New-Launcher @('podman')
    Assert-True ((Get-Call (Invoke-Launcher $l @('--', 'build')) 'run') -contains '--init') '--init missing (podman)'
    Remove-Launcher $l
}

function Test-TestSubcommandHasNoInit {
    $l = New-Launcher
    Assert-True (-not ((Get-Call (Invoke-Launcher $l @('test')) 'run') -contains '--init')) '--init must be absent'
    Remove-Launcher $l
}

function Test-WslPodmanStillUsesKeepId {
    $l = New-Launcher @('podman')
    Set-FakeUname $l 'Linux' '5.15.90.1-Microsoft-standard-WSL2'
    $run = Get-Call (Invoke-Launcher $l @('--', 'verify-inputs')) 'run'
    Assert-True ($run -contains '--userns=keep-id') 'keep-id missing'
    Remove-Launcher $l
}

function Test-SelinuxRelabelOnlyForPodman {
    $selinux = Join-Path ([IO.Path]::GetTempPath()) ('dspico-selinux-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $selinux | Out-Null
    $pod = New-Launcher @('podman')
    $run = Get-Call (Invoke-Launcher $pod @('--', 'x') @{ DSPICO_SELINUX_PATH = $selinux }) 'run'
    Assert-True ($run -contains "$($pod.Inputs):/inputs:ro,Z") 'inputs :ro,Z'
    Assert-True ($run -contains "$($pod.Outputs):/outputs:Z") 'outputs :Z'
    Assert-True ($run -contains 'dspico-cache:/cache') 'named volume must not be relabelled'
    Assert-True ($run -contains "$Repo/components.lock.json:/opt/dspico/components.lock.json:ro,z") 'lock :ro,z'

    $dock = New-Launcher
    $run = Get-Call (Invoke-Launcher $dock @('--', 'x') @{ DSPICO_SELINUX_PATH = $selinux }) 'run'
    Assert-Equal @($run | Where-Object { $_ -match '[Zz]$' }).Count 0 'docker must not relabel'

    Remove-Item $pod.Log
    $r = Invoke-Launcher $pod @('--', 'x') @{ DSPICO_SELINUX_PATH = "$selinux-absent" }
    $run = Get-Call $r 'run'
    Assert-True ($run -contains "$($pod.Inputs):/inputs:ro") 'inputs :ro without selinux'
    Assert-Equal @($run | Where-Object { $_ -match '[Zz]$' }).Count 0 'no relabel without selinux'
    Remove-Item -Recurse -Force $selinux
    Remove-Launcher $pod; Remove-Launcher $dock
}

function Test-BuildsOnEveryRunQuietlyBeforeRunning {
    $l = New-Launcher
    $r = Invoke-Launcher $l @('--', 'verify-inputs')
    $build = Get-Call $r 'build'
    Assert-Equal $build[([array]::IndexOf($build, '-t') + 1)] $Image 'image tag'
    Assert-Equal $build[-1] $Repo 'build context'
    Assert-True ($build -contains '-q') '-q missing'
    Assert-True (-not ($build -contains '--no-cache')) '--no-cache must be absent'
    Assert-True (-not (Test-Call $r 'image')) 'must not probe with image inspect'
    $subs = @($r.Calls | ForEach-Object { $_[1] })
    Assert-True ([array]::IndexOf($subs, 'build') -lt [array]::IndexOf($subs, 'run')) 'build before run'
    Remove-Launcher $l
}

function Test-RebuildFlagAddsNoCacheAndFullOutput {
    $l = New-Launcher
    $build = Get-Call (Invoke-Launcher $l @('-Rebuild', '--', 'verify-inputs')) 'build'
    Assert-True ($build -contains '--no-cache') '--no-cache missing'
    Assert-True (-not ($build -contains '-q')) '-q must be absent'
    Remove-Launcher $l
}

function Test-BuildFailureAbortsWithItsCodeAndNeverRuns {
    $l = New-Launcher
    $r = Invoke-Launcher $l @('--', 'verify-inputs') @{ FAKE_BUILD_RC = '9' }
    Assert-Equal $r.Rc 9 'exit code'
    Assert-True (Test-Call $r 'build') 'build must be attempted'
    Assert-True (-not (Test-Call $r 'run')) 'run must not happen'
    Remove-Launcher $l
}

function Test-ArgWithQuotesAndSpacesArrivesWhole {
    $l = New-Launcher
    $run = Get-Call (Invoke-Launcher $l @('--', 'build', 'a "b c" d', "it's")) 'run'
    Assert-Equal $run[-2..-1] @('a "b c" d', "it's") 'trailing args'
    Remove-Launcher $l
}

function Test-MountsKeptWholeWithSpaces {
    $l = New-Launcher
    $in = Join-Path $l.Tmp 'my inputs'
    $out = Join-Path $l.Tmp 'my outputs'
    New-Item -ItemType Directory -Path $in | Out-Null
    $run = Get-Call (Invoke-Launcher $l @('--', 'verify-inputs') @{ DSPICO_INPUTS = $in; DSPICO_OUTPUTS = $out }) 'run'
    Assert-True ($run -contains "${in}:/inputs:ro") 'inputs mount whole'
    Assert-True ($run -contains "${out}:/outputs") 'outputs mount whole'
    Assert-True (Test-Path $out -PathType Container) 'outputs dir must be created'
    Remove-Launcher $l
}

function Test-RelativePathsBecomeAbsolute {
    $l = New-Launcher
    New-Item -ItemType Directory -Path (Join-Path $l.Tmp 'rel-in') | Out-Null
    $r = Invoke-Launcher $l @('--', 'x') @{ DSPICO_INPUTS = 'rel-in'; DSPICO_OUTPUTS = 'rel-out' }
    $run = Get-Call $r 'run'
    Assert-True ($run -contains "$($l.Tmp)/rel-in:/inputs:ro") 'relative inputs'
    Assert-True ($run -contains "$($l.Tmp)/rel-out:/outputs") 'relative outputs'
    Remove-Launcher $l
}

function Test-MissingInputsDirFailsLoudly {
    $l = New-Launcher
    $r = Invoke-Launcher $l @('--', 'x') @{ DSPICO_INPUTS = (Join-Path $l.Tmp 'nope') }
    Assert-Equal $r.Rc 1 'exit code'
    Assert-True ($r.Out -match 'nope') 'message must name the path'
    Assert-True (-not (Test-Call $r 'run')) 'run must not happen'
    Remove-Launcher $l
}

function Test-CacheVolumeAndContainerFlags {
    $l = New-Launcher
    $run = Get-Call (Invoke-Launcher $l @('--', 'verify-inputs')) 'run'
    Assert-True ($run -contains '--rm') '--rm'
    Assert-True ($run -contains 'dspico-cache:/cache') 'cache volume'
    Assert-True ([array]::IndexOf($run, $Image) -lt [array]::IndexOf($run, 'verify-inputs')) 'image before args'
    Remove-Launcher $l
}

function Test-EnvFlagsForwarded {
    $l = New-Launcher
    $run = Get-Call (Invoke-Launcher $l @('--', 'build') @{ ENABLE_WRFUXXED = '1'; ENABLE_NTRBOOT = '1' }) 'run'
    Assert-True ($run -contains 'ENABLE_WRFUXXED=1') 'WRFUXXED'
    Assert-True ($run -contains 'ENABLE_NTRBOOT=1') 'NTRBOOT'
    Assert-True ([array]::IndexOf($run, 'ENABLE_NTRBOOT=1') -lt [array]::IndexOf($run, $Image)) 'env before image'
    Remove-Launcher $l
}

function Test-EnvFlagsNotForwardedWhenUnset {
    $l = New-Launcher
    $run = Get-Call (Invoke-Launcher $l @('--', 'build')) 'run'
    Assert-Equal @($run | Where-Object { $_ -like 'ENABLE_*' }).Count 0 'no ENABLE_ args'
    Remove-Launcher $l
}

function Test-ExitCodePropagated {
    $l = New-Launcher
    Assert-Equal (Invoke-Launcher $l @('--', 'build') @{ FAKE_RC = '7' }).Rc 7 'exit code'
    Remove-Launcher $l
}

function Test-ArgsPassedThroughAfterImage {
    $l = New-Launcher
    $run = Get-Call (Invoke-Launcher $l @('--', 'verify-inputs')) 'run'
    Assert-Equal $run[-2..-1] @($Image, 'verify-inputs') 'tail'
    Remove-Launcher $l
}

function Test-ArgsWithSpacesAndOptionsPassThroughIntact {
    $l = New-Launcher
    $run = Get-Call (Invoke-Launcher $l @('build', '--ntrboot', 'a b', '--engine')) 'run'
    Assert-Equal $run[-4..-1] @('build', '--ntrboot', 'a b', '--engine') 'tail'
    Remove-Launcher $l
}

function Test-LockMountedReadOnlyByDefault {
    $l = New-Launcher
    $run = Get-Call (Invoke-Launcher $l @('--', 'build')) 'run'
    Assert-True ($run -contains "$Repo/components.lock.json:/opt/dspico/components.lock.json:ro") 'lock :ro'
    Remove-Launcher $l
}

function Test-LockMountedReadWriteForUpdateLock {
    $l = New-Launcher
    $run = Get-Call (Invoke-Launcher $l @('--', 'update-lock')) 'run'
    Assert-True ($run -contains "$Repo/components.lock.json:/opt/dspico/components.lock.json:rw") 'lock :rw'
    Remove-Launcher $l
}

function Test-WorksFromAnotherCwd {
    $l = New-Launcher
    $elsewhere = Join-Path $l.Tmp 'elsewhere'
    New-Item -ItemType Directory -Path $elsewhere | Out-Null
    $r = Invoke-Launcher $l @('-Rebuild', '--', 'build') @{} $elsewhere
    Assert-Equal $r.Rc 0 'exit code'
    Assert-Equal (Get-Call $r 'build')[-1] $Repo 'build context'
    Remove-Launcher $l
}

function Test-TestSubcommandBuildsTestTargetAndPassesPytestArgs {
    $l = New-Launcher
    $r = Invoke-Launcher $l @('test', '-q', 'tests/test_lock.py')
    $build = Get-Call $r 'build'
    Assert-Equal $build[([array]::IndexOf($build, '--target') + 1)] 'test' 'target'
    Assert-Equal $build[([array]::IndexOf($build, '-t') + 1)] 'dspico-test' 'tag'
    Assert-Equal $build[-1] $Repo 'context'
    $run = Get-Call $r 'run'
    Assert-Equal $run[([array]::IndexOf($run, 'dspico-test'))..($run.Count - 1)] @('dspico-test', 'python3', '-m', 'pytest', '-q', 'tests/test_lock.py') 'tail'
    Assert-Equal @($run | Where-Object { $_ -like '*:/inputs:ro' }).Count 0 'no inputs mount'
    Remove-Launcher $l
}

function Test-TestSubcommandPropagatesExitCode {
    $l = New-Launcher
    Assert-Equal (Invoke-Launcher $l @('test') @{ FAKE_RC = '3' }).Rc 3 'exit code'
    Remove-Launcher $l
}

function Test-EngineOptionWithoutValueExits2 {
    $l = New-Launcher
    $r = Invoke-Launcher $l @('-Engine')
    Assert-Equal $r.Rc 2 'exit code'
    Assert-True ($r.Out -match 'needs docker or podman') 'message'
    Assert-Equal $r.Calls.Count 0 'engine calls'
    Remove-Launcher $l
}

function Test-ColonFormEngineViaFile {
    $l = New-Launcher @('docker', 'podman')
    $r = Invoke-Launcher $l @('-Engine:podman', '--', 'x')
    Assert-Equal ($r.Calls | ForEach-Object { $_[0] } | Select-Object -Unique) 'podman' 'engine'
    Remove-Launcher $l
}

# Windows users run "& .\build.ps1 ..." from a prompt: $args then holds "-Engine:", value, ...
function Test-ColonFormsInProcess {
    $l = New-Launcher @('docker', 'podman')
    $r = Invoke-Launcher $l @() @{} $null $BuildPs1 "& '$BuildPs1' -Engine:podman -Rebuild:`$true -- x"
    Assert-Equal ($r.Calls | ForEach-Object { $_[0] } | Select-Object -Unique) 'podman' 'engine'
    Assert-True ((Get-Call $r 'build') -contains '--no-cache') '-Rebuild:$true must rebuild'
    Remove-Item $l.Log
    $r = Invoke-Launcher $l @() @{} $null $BuildPs1 "& '$BuildPs1' -Rebuild:`$false x"
    $build = Get-Call $r 'build'
    Assert-True (-not ($build -contains '--no-cache')) '-Rebuild:$false must not rebuild'
    Assert-Equal (Get-Call $r 'run')[-1] 'x' 'pipeline arg after the false switch'
    Remove-Launcher $l
}

function Test-InProcessBareRebuildKeepsLiteralTrueAsPipelineArg {
    $l = New-Launcher
    $r = Invoke-Launcher $l @() @{} $null $BuildPs1 "& '$BuildPs1' -Rebuild True"
    Assert-True ((Get-Call $r 'build') -contains '--no-cache') '-Rebuild must rebuild'
    Assert-Equal (Get-Call $r 'run')[-1] 'True' 'literal True stays a pipeline arg'
    Remove-Launcher $l
}

function Test-WindowsArgEscapingGateCoversLegacyPwsh7 {
    Import-LauncherFunction 'Test-NeedsWindowsArgEscaping'
    Assert-True (Test-NeedsWindowsArgEscaping 5 1) '5.1'
    Assert-True (Test-NeedsWindowsArgEscaping 7 0) '7.0'
    Assert-True (Test-NeedsWindowsArgEscaping 7 2) '7.2'
    Assert-True (-not (Test-NeedsWindowsArgEscaping 7 3)) '7.3'
    Assert-True (-not (Test-NeedsWindowsArgEscaping 7 4)) '7.4'
    Assert-True (-not (Test-NeedsWindowsArgEscaping 8 0)) '8.0'
}

function Test-UnknownOptionReachesRunAfterImage {
    $l = New-Launcher
    $run = Get-Call (Invoke-Launcher $l @('--bogus', 'x')) 'run'
    Assert-Equal $run[-3..-1] @($Image, '--bogus', 'x') 'tail'
    Remove-Launcher $l
}

function Test-UnreadableVersionFailsBeforeAnyBuild {
    $l = New-Launcher
    $fake = Join-Path $l.Tmp 'repo'
    New-Item -ItemType Directory -Path (Join-Path $fake 'dspico_build') | Out-Null
    Copy-Item $BuildPs1 $fake
    Set-Content (Join-Path $fake 'dspico_build/__init__.py') '# no version here'
    $r = Invoke-Launcher $l @('--', 'x') @{} $null (Join-Path $fake 'build.ps1')
    Assert-Equal $r.Rc 1 'exit code'
    Assert-True ($r.Out -match 'cannot read the version') 'message'
    Assert-True (-not (Test-Call $r 'build')) 'no build'
    Assert-True (-not (Test-Call $r 'run')) 'no run'
    Remove-Launcher $l
}

# Loads one function out of build.ps1 without running the script.
function Import-LauncherFunction([string]$Name) {
    $ast = [System.Management.Automation.Language.Parser]::ParseFile($BuildPs1, [ref]$null, [ref]$null)
    $fn = $ast.Find({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq $Name }, $true)
    Assert-True ($null -ne $fn) "$Name not defined in build.ps1"
    $text = $fn.Extent.Text -replace '^function ', 'function global:'
    . ([scriptblock]::Create($text))
}

function Test-WindowsArgEscaping {
    Import-LauncherFunction 'ConvertTo-WindowsArg'
    Assert-Equal (ConvertTo-WindowsArg 'plain') 'plain' 'plain'
    Assert-Equal (ConvertTo-WindowsArg '') '""' 'empty'
    Assert-Equal (ConvertTo-WindowsArg 'a "b c"') '"a \"b c\""' 'quotes and space'
    Assert-Equal (ConvertTo-WindowsArg 'say"hi') 'say\"hi' 'quote without space'
    Assert-Equal (ConvertTo-WindowsArg 'C:\path with space\') '"C:\path with space\\"' 'trailing backslash'
    Assert-Equal (ConvertTo-WindowsArg 'a\"b c') '"a\\\"b c"' 'backslash before quote'
    Assert-Equal (ConvertTo-WindowsArg 'C:\nospace\') 'C:\nospace\' 'backslashes left alone when unquoted'
}

function Test-Ps51Syntax {
    $text = Get-Content -Raw $BuildPs1
    $tokens = $null; $errors = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseInput($text, [ref]$tokens, [ref]$errors)
    Assert-Equal $errors.Count 0 'parse errors'
    $bad = @($tokens | Where-Object { $_.Kind -in 'QuestionQuestion', 'QuestionQuestionEquals', 'QuestionDot', 'QuestionLBracket', 'QuestionMark', 'AndAnd', 'OrOr' })
    Assert-Equal $bad.Count 0 ('PS 7-only tokens: ' + (($bad | ForEach-Object { $_.Text }) -join ' '))
    $ternary = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.TernaryExpressionAst] -or $n -is [System.Management.Automation.Language.PipelineChainAst] }, $true)
    Assert-Equal $ternary.Count 0 'ternary / pipeline chain'
    Assert-True ($text -notmatch 'ForEach-Object\s+-Parallel') '-Parallel is PS 7 only'
}

$failed = 0
$cases = Get-ChildItem function:Test-* | Where-Object { $_.Name -ne 'Test-Call' } | Sort-Object Name
foreach ($case in $cases) {
    try {
        & $case.Name
        Write-Host "PASS $($case.Name)"
    }
    catch {
        $failed++
        Write-Host "FAIL $($case.Name): $($_.Exception.Message)"
    }
}
Write-Host "$($cases.Count - $failed)/$($cases.Count) passed"
exit ([int]($failed -gt 0))
