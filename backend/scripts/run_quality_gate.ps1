$ErrorActionPreference = "Stop"
$project = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$backend = Join-Path $project "backend"
$frontend = Join-Path $project "frontend"
$python = "D:\anaconda3\envs\aiwardrobe\python.exe"

Push-Location $backend
try {
    $env:PYTHONPATH = (Get-Location).Path
    $env:EMBEDDING_PROVIDER = "hash"
    $env:EMBEDDING_MODEL = "test-hash-512"
    $env:EMBEDDING_DIMENSIONS = "512"
    & $python -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw "backend tests failed" }
    & $python -m evaluation.evaluate_recommendations --strict
    if ($LASTEXITCODE -ne 0) { throw "recommendation quality gate failed" }
    & $python -m evaluation.evaluate_rag --strict
    if ($LASTEXITCODE -ne 0) { throw "RAG quality gate failed" }
} finally {
    Pop-Location
}

Push-Location $frontend
try {
    & ".\node_modules\.bin\tsc.cmd" --noEmit --incremental false
    if ($LASTEXITCODE -ne 0) { throw "TypeScript check failed" }
    & "C:\Program Files\nodejs\npm.cmd" run test:e2e
    if ($LASTEXITCODE -ne 0) { throw "Playwright tests failed" }
} finally {
    Pop-Location
}

Write-Host "QUALITY_GATE_OK"
