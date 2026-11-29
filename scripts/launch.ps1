$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$steamFlow = Join-Path $PSScriptRoot 'flow.py'
$steamArgs = ConvertTo-Json -InputObject @($args) -Compress
$candidates = if ($env:STEAM_PYTHON) { $env:STEAM_PYTHON } else { 'py.exe', 'python3.exe', 'python.exe' }
foreach ($candidate in $candidates) {
    $interpreter = Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (!$interpreter) { continue }
    $flags = @()
    if ($interpreter.Name -eq 'py.exe') { $flags = @('-3') }
    & $interpreter.Source @flags -c 'import sys; sys.exit(sys.version_info < (3,10))' 2>$null
    if ($LASTEXITCODE -ne 0) { continue }
    $steamArgs | & $interpreter.Source @flags $steamFlow --argv-stdin
    exit $LASTEXITCODE
}
Write-Error 'Python 3.10+ required. Set STEAM_PYTHON to an installed interpreter.'
exit 1
