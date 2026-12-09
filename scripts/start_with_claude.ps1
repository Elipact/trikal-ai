# Start TRIKAL AI with an Anthropic API key available to the server, for this window only.
#
#   powershell -ExecutionPolicy Bypass -File scripts\start_with_claude.ps1 [-Port 8766]
#
# The key is typed here with hidden input. It is kept only in this process's environment: not
# written to disk, not shown, not logged, gone when this window closes. The app still sends nothing
# unless its AI policy allows it and each send is confirmed in the page.
param([int]$Port = 8766)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

$secure = Read-Host "Anthropic API key (typing is hidden)" -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
    $env:ANTHROPIC_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
}
if ([string]::IsNullOrWhiteSpace($env:ANTHROPIC_API_KEY)) {
    Write-Host "No key entered; the server was not started."
    exit 1
}
$env:ANTHROPIC_API_KEY = $env:ANTHROPIC_API_KEY.Trim()

Write-Host "Starting TRIKAL AI with Claude on http://127.0.0.1:$Port - close this window to stop it."
& .\.venv\Scripts\python.exe -m uvicorn apps.api.main:app --host 127.0.0.1 --port $Port --no-access-log
