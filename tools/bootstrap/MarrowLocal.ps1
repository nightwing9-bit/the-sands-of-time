# PowerShell 7. Forward the same operation and GNU-style options as the shell entry point.
$file = 'marrow_local.py'
if ($args.Count -gt 0 -and $args[0] -cin @('host-check', 'host-prepare')) {
    & (Join-Path $PSScriptRoot 'MarrowHost.ps1') @args
    exit $LASTEXITCODE
}
if ($args.Count -gt 0 -and $args[0] -cin @('workflow', 'revenant-runtime')) {
    $file = if ($args[0] -ceq 'workflow') { 'ghostlap_workflow.py' } else { 'revenant_runtime.py' }
    $args = @($args | Select-Object -Skip 1)
}
$entry = Join-Path $PSScriptRoot $file
foreach ($candidate in @('py', 'python3', 'python')) {
    $python = Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -eq $python) { continue }
    if ($python.Source -like '*\Microsoft\WindowsApps\*') { continue }
    $prefix = @()
    if ($candidate -eq 'py') { $prefix = @('-3') }
    & $python.Source @prefix -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>$null
    if ($LASTEXITCODE -eq 0) {
        & $python.Source @prefix -B $entry @args
        exit $LASTEXITCODE
    }
}
$operation = if ($args.Count -and $args[0] -cin @('discover', 'preflight', 'plan', 'status', 'verify', 'launch', 'open', 'stop', 'restart')) { $args[0] } else { 'unknown' }
[ordered]@{
    schemaVersion = 1; operation = $operation; ok = $false; code = 'MISSING_PREREQUISITE'
    ownership = $null; path = $null; data = @{}; missingPrerequisites = @('python>=3.10')
    error = @{ message = 'Python 3.10 or newer is required.' }
    recovery = 'Run this entry point with host-check APP, then host-prepare APP python for the supported preparation path.'
} | ConvertTo-Json -Depth 4 -Compress
exit 3
