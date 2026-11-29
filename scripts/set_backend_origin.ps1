param(
    [Parameter(Mandatory = $true)]
    [string]$BackendOrigin
)

$ErrorActionPreference = "Stop"
$project = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $project ".env.cloudflare.local"

if (-not (Test-Path -LiteralPath $envPath)) {
    throw "Missing $envPath"
}

$uri = [Uri]$BackendOrigin
if ($uri.Scheme -ne "https" -or -not $uri.Host) {
    throw "BackendOrigin must be a valid HTTPS URL"
}

$normalized = $BackendOrigin.TrimEnd("/")
$content = Get-Content -LiteralPath $envPath -Raw
if ($content -match "(?m)^\s*BACKEND_ORIGIN\s*=") {
    $content = [regex]::Replace(
        $content,
        "(?m)^\s*BACKEND_ORIGIN\s*=.*$",
        "BACKEND_ORIGIN=$normalized"
    )
} else {
    $content = $content.TrimEnd() + "`r`nBACKEND_ORIGIN=$normalized`r`n"
}
[IO.File]::WriteAllText($envPath, $content, [Text.UTF8Encoding]::new($false))

Push-Location (Join-Path $project "frontend")
try {
    & "C:\Program Files\nodejs\npm.cmd" run deploy:worker
    if ($LASTEXITCODE -ne 0) {
        throw "Worker deployment failed"
    }
} finally {
    Pop-Location
}
