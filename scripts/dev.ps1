<#
.SYNOPSIS
    Commandes de développement sous Windows PowerShell (équivalent du Makefile).

.EXAMPLE
    .\scripts\dev.ps1 lint
    .\scripts\dev.ps1 typecheck
    .\scripts\dev.ps1 test
    .\scripts\dev.ps1 models
    .\scripts\dev.ps1 up
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet(
        "help", "install", "lint", "typecheck", "test", "check",
        "db-up", "db-down", "redis-up", "redis-down",
        "test-db", "test-slow", "migrate", "worker", "ui",
        "models", "up", "down", "logs"
    )]
    [string]$Task = "help"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$DbContainer = if ($env:DB_CONTAINER) { $env:DB_CONTAINER } else { "ta-postgres-test" }
$DbImage = if ($env:DB_IMAGE) { $env:DB_IMAGE } else { "pgvector/pgvector:pg16" }
$DbPort = if ($env:DB_PORT) { $env:DB_PORT } else { "5433" }
$TestDatabaseUrl = if ($env:TEST_DATABASE_URL) { $env:TEST_DATABASE_URL } else { "postgresql+psycopg://traffic:traffic-test@127.0.0.1:$DbPort/traffic_test" }

$RedisContainer = if ($env:REDIS_CONTAINER) { $env:REDIS_CONTAINER } else { "ta-redis" }
$RedisImage = if ($env:REDIS_IMAGE) { $env:REDIS_IMAGE } else { "redis:7-alpine" }
$RedisPort = if ($env:REDIS_PORT) { $env:REDIS_PORT } else { "6380" }
$TestRedisUrl = if ($env:TEST_REDIS_URL) { $env:TEST_REDIS_URL } else { "redis://127.0.0.1:$RedisPort/15" }

$ModelSpecs = @(
    @{
        Path   = "models/yolo26n.pt"
        Url    = "https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26n.pt"
        Sha256 = "9b09cc8bf347f0fc8a5f7657480587f25db09b34bf33b0652110fb03a8ad4fef"
    },
    @{
        Path   = "models/face.onnx"
        Url    = "https://huggingface.co/AdamCodd/YOLOv11n-face-detection/resolve/main/model.onnx"
        Sha256 = "2dfe14171f5b76a05f9bcf0dac7f94b7bff4416b1f29eff7c9ef5830f51c5719"
    },
    @{
        Path   = "models/plate.onnx"
        Url    = "https://huggingface.co/morsetechlab/yolov11-license-plate-detection/resolve/main/license-plate-finetune-v1n.onnx"
        Sha256 = "693133a1db97a3ba1e90068986f80afb72c3fcddb681e57181a89a9a3dc351d6"
    }
)

function Invoke-Checked {
    param([scriptblock]$Command)
    & $Command
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}

function Ensure-Models {
    New-Item -ItemType Directory -Force -Path "models" | Out-Null
    foreach ($spec in $ModelSpecs) {
        if (Test-Path $spec.Path) {
            $existing = (Get-FileHash -Path $spec.Path -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($existing -eq $spec.Sha256) {
                Write-Host "$($spec.Path) déjà présent et vérifié"
                continue
            }
            Write-Warning "$($spec.Path) : empreinte invalide, retéléchargement..."
        }
        $tmp = "$($spec.Path).tmp"
        Write-Host "Téléchargement de $($spec.Path)..."
        Invoke-WebRequest -Uri $spec.Url -OutFile $tmp
        $actual = (Get-FileHash -Path $tmp -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($actual -ne $spec.Sha256) {
            Remove-Item -Force $tmp -ErrorAction SilentlyContinue
            throw "Empreinte SHA-256 invalide pour $($spec.Path) : attendu $($spec.Sha256), reçu $actual"
        }
        Move-Item -Force $tmp $spec.Path
        Write-Host "$($spec.Path) vérifié"
    }
}

function Start-PostgresLocal {
    $existing = @(docker ps -a --filter "name=^/${DbContainer}$" --format "{{.Names}}")
    if ($existing -contains $DbContainer) {
        Invoke-Checked { docker start $DbContainer | Out-Null }
    }
    else {
        Invoke-Checked {
            docker run -d --name $DbContainer `
                -e POSTGRES_USER=traffic -e POSTGRES_PASSWORD=traffic-test -e POSTGRES_DB=traffic_test `
                -p "127.0.0.1:${DbPort}:5432" $DbImage | Out-Null
        }
    }
    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        while ($true) {
            docker exec $DbContainer pg_isready -U traffic -d traffic_test 2>&1 | Out-Null
            if ($LASTEXITCODE -eq 0) { break }
            Start-Sleep -Seconds 1
        }
    }
    finally {
        $ErrorActionPreference = $prevPref
    }
    $exists = docker exec $DbContainer psql -U traffic -d traffic_test -tAc "SELECT 1 FROM pg_database WHERE datname = 'traffic'"
    if (($exists | Out-String).Trim() -ne "1") {
        Invoke-Checked { docker exec $DbContainer psql -U traffic -d traffic_test -qc "CREATE DATABASE traffic" }
    }
    Write-Host "PostgreSQL prêt sur 127.0.0.1:$DbPort"
}

function Start-RedisLocal {
    $existing = @(docker ps -a --filter "name=^/${RedisContainer}$" --format "{{.Names}}")
    if ($existing -contains $RedisContainer) {
        Invoke-Checked { docker start $RedisContainer | Out-Null }
    }
    else {
        Invoke-Checked {
            docker run -d --name $RedisContainer -p "127.0.0.1:${RedisPort}:6379" $RedisImage | Out-Null
        }
    }
    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        while ($true) {
            docker exec $RedisContainer redis-cli ping 2>&1 | Out-Null
            if ($LASTEXITCODE -eq 0) { break }
            Start-Sleep -Seconds 1
        }
    }
    finally {
        $ErrorActionPreference = $prevPref
    }
    Write-Host "Redis prêt sur 127.0.0.1:$RedisPort"
}

switch ($Task) {
    "help" {
        Write-Host "Usage : .\scripts\dev.ps1 <tâche>"
        Write-Host "Tâches : install, lint, typecheck, test, check, db-up, db-down, redis-up, redis-down, test-db, test-slow, migrate, worker, ui, models, up, down, logs"
    }
    "install" {
        Invoke-Checked { uv sync }
    }
    "lint" {
        Invoke-Checked { uv run ruff check . }
        Invoke-Checked { uv run ruff format --check . }
    }
    "typecheck" {
        Invoke-Checked { uv run mypy }
    }
    "test" {
        Invoke-Checked { uv run pytest }
    }
    "check" {
        Invoke-Checked { uv run ruff check . }
        Invoke-Checked { uv run ruff format --check . }
        Invoke-Checked { uv run mypy }
        Invoke-Checked { uv run pytest }
    }
    "db-up" {
        Start-PostgresLocal
    }
    "db-down" {
        Invoke-Checked { docker stop $DbContainer }
    }
    "redis-up" {
        Start-RedisLocal
    }
    "redis-down" {
        Invoke-Checked { docker stop $RedisContainer }
    }
    "test-db" {
        Start-PostgresLocal
        Start-RedisLocal
        $env:TA_TEST_DATABASE_URL = $TestDatabaseUrl
        $env:TA_TEST_REDIS_URL = $TestRedisUrl
        $env:TA_REQUIRE_DB = "1"
        Invoke-Checked { uv run pytest }
    }
    "test-slow" {
        Start-PostgresLocal
        Start-RedisLocal
        $env:TA_TEST_DATABASE_URL = $TestDatabaseUrl
        $env:TA_TEST_REDIS_URL = $TestRedisUrl
        $env:TA_REQUIRE_DB = "1"
        Invoke-Checked { uv run pytest -m slow --no-cov }
    }
    "migrate" {
        Invoke-Checked { uv run alembic upgrade head }
    }
    "worker" {
        Invoke-Checked { uv run arq traffic_agent.worker.WorkerSettings }
    }
    "ui" {
        Invoke-Checked { uv run traffic-agent ui }
    }
    "models" {
        Ensure-Models
    }
    "up" {
        Ensure-Models
        Invoke-Checked { docker compose up -d --build --wait }
        $port = if ($env:TA_API_PORT) { $env:TA_API_PORT } else { "8000" }
        $uiPort = if ($env:TA_UI_PORT) { $env:TA_UI_PORT } else { "8501" }
        Write-Host "API prête : http://127.0.0.1:$port/docs"
        Write-Host "Interface Streamlit : http://127.0.0.1:$uiPort"
    }
    "down" {
        Invoke-Checked { docker compose down }
    }
    "logs" {
        Invoke-Checked { docker compose logs -f api worker ui }
    }
}
