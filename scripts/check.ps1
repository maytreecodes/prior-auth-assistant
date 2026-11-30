# Runs every pre-commit check (Windows PowerShell). Integration tests need: docker compose up -d db
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

function Invoke-Step([string]$Dir, [string[]]$Cmd) {
    Push-Location $Dir
    try {
        & $Cmd[0] $Cmd[1..($Cmd.Length - 1)]
        if ($LASTEXITCODE -ne 0) { throw "Failed in ${Dir}: $($Cmd -join ' ')" }
    } finally { Pop-Location }
}

Write-Host "== backend =="
Invoke-Step "backend" @("uv", "run", "ruff", "check", ".", "../scripts")
Invoke-Step "backend" @("uv", "run", "ruff", "format", "--check", ".", "../scripts")
Invoke-Step "backend" @("uv", "run", "mypy", "app")
Invoke-Step "backend" @("uv", "run", "pytest", "-q")

if (Test-Path "frontend/package.json") {
    Write-Host "== frontend =="
    Invoke-Step "frontend" @("npm", "run", "lint")
    Invoke-Step "frontend" @("npm", "run", "typecheck")
    Invoke-Step "frontend" @("npm", "test")
    Invoke-Step "frontend" @("npm", "run", "build")
}
Write-Host "All checks passed."
