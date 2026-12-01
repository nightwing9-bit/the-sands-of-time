# Interpreter-independent Windows preparation. Application and component are fixed selections.
$operation, $application, $component, $authorization = $args
if ($application -cnotin @('ghostlap', 'revenant') -or $operation -cnotin @('host-check', 'host-prepare')) { exit 2 }

function Resolve-MarrowPython {
    foreach ($candidate in @('py', 'python3', 'python')) {
        $cmd = Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (!$cmd -or $cmd.Source -like '*\Microsoft\WindowsApps\*') { continue }
        $prefix = @()
        if ($candidate -eq 'py') { $prefix = @('-3') }
        & $cmd.Source @prefix -I -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { return @{ Command = $cmd.Source; Prefix = $prefix } }
    }
}
function Test-MarrowNode {
    if (!(Get-Command node -ErrorAction SilentlyContinue) -or !(Get-Command npm.cmd -ErrorAction SilentlyContinue)) { return $false }
    & node -e 'process.exit(Number(process.versions.node.split(".")[0]) < 20 ? 1 : 0)' 2>$null
    return $LASTEXITCODE -eq 0
}
function Test-MarrowDocker {
    if (!(Get-Command docker -ErrorAction SilentlyContinue)) { return $false }
    & docker compose version 2>$null | Out-Null
    return $LASTEXITCODE -eq 0
}
function Test-MarrowBrowser {
    if ($env:MARROW_BROWSER_EXECUTABLE -and (Test-Path -LiteralPath $env:MARROW_BROWSER_EXECUTABLE -PathType Leaf)) { return $true }
    foreach ($root in @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA)) {
        if (!$root) { continue }
        foreach ($path in @('Google\Chrome\Application\chrome.exe', 'Microsoft\Edge\Application\msedge.exe', 'Chromium\Application\chrome.exe')) {
            if (Test-Path -LiteralPath (Join-Path $root $path) -PathType Leaf) { return $true }
        }
    }
    return $false
}
function Test-MarrowMcp {
    if (!(Test-MarrowNode)) { return $false }
    Push-Location (Join-Path $PSScriptRoot '..\..')
    try {
        & node --input-type=module -e 'import {missingPackages} from "./tools/marrow-runtime-mcp/dependencies.mjs"; process.exit(missingPackages().length ? 1 : 0)' 2>$null
        return $LASTEXITCODE -eq 0
    } finally { Pop-Location }
}

if ($operation -ceq 'host-check') {
    $docker = if ($application -ceq 'ghostlap') { Test-MarrowDocker } else { $null }
    $drive = [System.IO.DriveInfo]::new([System.IO.Path]::GetPathRoot($PSScriptRoot))
    [ordered]@{
        schemaVersion = 1; application = $application; os = 'Windows'; architecture = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
        freeKiB = [Math]::Floor($drive.AvailableFreeSpace / 1KB); git = [bool](Get-Command git -ErrorAction SilentlyContinue)
        kiro = [bool](Get-Command kiro-cli -ErrorAction SilentlyContinue); python310 = [bool](Resolve-MarrowPython)
        node20AndNpm = Test-MarrowNode; dockerCompose = $docker; systemBrowserCandidate = Test-MarrowBrowser
        checkpoint = 'HOST_DISCOVERED'; next = 'host-prepare APP COMPONENT or retry workflow discovery'
    } | ConvertTo-Json -Compress
    exit 0
}

$plan = @{
    python = @('Python.Python.3.13', 'https://www.python.org/downloads/windows/', { [bool](Resolve-MarrowPython) })
    node = @('OpenJS.NodeJS.LTS', 'https://nodejs.org/en/download', { Test-MarrowNode })
    docker = @('Docker.DockerDesktop', 'https://docs.docker.com/desktop/setup/install/windows-install/', { Test-MarrowDocker })
    browser = @('Google.Chrome', 'https://www.google.com/chrome/', { Test-MarrowBrowser })
    mcp = @('npm', 'docs/marrow-local/mcp.md', { Test-MarrowMcp })
}
if ($component -cnotin $plan.Keys -or ($application -ceq 'revenant' -and $component -ceq 'docker')) { exit 2 }
$id, $documentation, $verify = $plan[$component]
function Report($checkpoint, $method, $next) {
    [ordered]@{ application = $application; component = $component; checkpoint = $checkpoint
        method = $method; package = $id; documentation = $documentation; authorization = '--allow-install'
        next = $next; completionEvidence = 'host-check and post-install version or pinned package check'
    } | ConvertTo-Json -Compress
}
if (& $verify) { Report VERIFIED existing 'Continue launch discovery or retry the blocked step'; exit 0 }
$method = if ($component -ceq 'mcp') { 'npm' } else { 'winget' }
if ($method -eq 'winget' -and !(Get-Command winget -ErrorAction SilentlyContinue)) {
    Report MANUAL_ACTION_REQUIRED official-installer 'Use the official installer for this CPU, finish OS approvals and any reboot, and rerun host-check'
    exit 3
}
if ($method -eq 'npm' -and !(Test-MarrowNode)) { Report PREREQUISITE_REQUIRED npm 'Prepare Node and npm first'; exit 3 }
if ($authorization -cne '--allow-install') { Report AUTHORIZATION_REQUIRED $method 'Rerun host-prepare APP COMPONENT --allow-install'; exit 4 }
Report INSTALL_STARTED $method 'If interrupted, rerun this exact host-prepare command'
if ($method -eq 'npm') {
    & npm.cmd --prefix (Join-Path $PSScriptRoot '..\marrow-runtime-mcp') run prepare-local | Out-Host
} else {
    $wingetArgs = @('install', '--exact', '--id', $id, '--source', 'winget')
    if ($component -ceq 'node') { $wingetArgs += @('--version', '24.21.0') }
    & winget @wingetArgs | Out-Host
}
if ($LASTEXITCODE -ne 0) { Report INSTALL_INTERRUPTED $method 'Resolve the installer error, then rerun the same command'; exit 7 }
if (!(& $verify)) { Report RECHECK_REQUIRED $method 'Open a fresh shell and finish elevation, virtualization or reboot if prompted'; exit 3 }
Report VERIFIED $method 'Continue launch discovery or retry the blocked step'
