#Requires -Version 5.1
<#
.SYNOPSIS
    Sentinel Local Installer for Windows 10/11 (installs Git + Docker Desktop via winget and starts Sentinel).
.EXAMPLE
    irm https://sentinel.etentlabs.com/install.ps1 | iex
    .\scripts\install.ps1 -DryRun
#>
param(
    [switch]$DryRun,
    [switch]$SkipStart,
    [string]$InstallDir = (Join-Path $env:USERPROFILE ".sentinel\app"),
    [string]$RepoUrl = "https://github.com/OkayJosh/sentinel.git",
    [int]$Port = 8091
)

$ErrorActionPreference = "Stop"

function Write-Sentinel([string]$Message) {
    Write-Host "[sentinel] $Message"
}

function Invoke-Step([string]$Description, [scriptblock]$Action) {
    if ($DryRun) {
        Write-Host "[dry-run] $Description"
    } else {
        Write-Sentinel $Description
        & $Action
    }
}

function Ensure-Winget {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        if ($DryRun) {
            Write-Host "[dry-run] winget check (not installed on host)"
            return
        }
        throw "winget is required to auto-install Git and Docker Desktop. Install 'App Installer' from the Microsoft Store and re-run."
    }
}

function Ensure-Git {
    if (Get-Command git -ErrorAction SilentlyContinue) {
        Write-Sentinel "git is already installed."
        return
    }
    Invoke-Step "Installing Git via winget..." {
        winget install --id Git.Git -e --source winget --accept-package-agreements --accept-source-agreements
    }
}

function Ensure-Docker {
    if (Get-Command docker -ErrorAction SilentlyContinue) {
        Write-Sentinel "Docker CLI is already installed."
        return
    }
    Invoke-Step "Installing Docker Desktop via winget..." {
        winget install --id Docker.DockerDesktop -e --source winget --accept-package-agreements --accept-source-agreements
        Write-Sentinel "Docker Desktop installed. Enable WSL 2 if prompted, reboot if required, then re-run this script."
    }
}

function Wait-ForDocker {
    if ($DryRun) {
        Write-Host "[dry-run] wait for docker daemon"
        return
    }
    $dockerExe = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
    if ((Test-Path $dockerExe) -and -not (docker info 2>$null)) {
        Write-Sentinel "Launching Docker Desktop..."
        Start-Process $dockerExe | Out-Null
    }
    for ($i = 0; $i -lt 45; $i++) {
        docker info 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) {
            return
        }
        Start-Sleep -Seconds 2
    }
    throw "Docker daemon is not responding yet. Start Docker Desktop (with WSL 2 enabled) and re-run."
}

function Sync-Repo {
    $parent = Split-Path -Parent $InstallDir
    if (Test-Path (Join-Path $InstallDir ".git")) {
        Invoke-Step "Updating Sentinel in $InstallDir..." {
            git -C $InstallDir pull --ff-only
        }
    } else {
        Invoke-Step "Cloning Sentinel into $InstallDir..." {
            if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
            git clone $RepoUrl $InstallDir
        }
    }
}

function Ensure-EnvFile {
    $envPath = Join-Path $InstallDir ".env"
    $samplePath = Join-Path $InstallDir ".env.sample"
    if (-not (Test-Path $envPath)) {
        Invoke-Step "Creating default .env from .env.sample..." {
            if (Test-Path $samplePath) {
                Copy-Item $samplePath $envPath
            } else {
                New-Item -ItemType File -Path $envPath -Force | Out-Null
            }
        }
    }
}

function Start-SentinelStack {
    if ($SkipStart) {
        Write-Sentinel "Skipping container startup (-SkipStart)."
        return
    }
    $composeFile = Join-Path $InstallDir "docker-compose.local.yaml"
    if (-not (Test-Path $composeFile)) {
        $composeFile = Join-Path $InstallDir "docker-compose-dev.yaml"
    }
    Invoke-Step "docker compose -f $composeFile up --build -d" {
        docker compose -f $composeFile up --build -d
    }
    if ($DryRun) { return }

    Write-Sentinel "Waiting for http://127.0.0.1:$Port/healthz ..."
    for ($i = 0; $i -lt 45; $i++) {
        try {
            $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/healthz" -UseBasicParsing -TimeoutSec 3
            if ($resp.StatusCode -eq 200) {
                Write-Sentinel "Ready!"
                Write-Sentinel "  Live Dashboard: http://127.0.0.1:$Port/ui"
                Write-Sentinel "  API Docs:       http://127.0.0.1:$Port/docs"
                Write-Sentinel "  Landing:        http://127.0.0.1:$Port/"
                return
            }
        } catch { }
        Start-Sleep -Seconds 2
    }
    throw "Sentinel API did not become healthy in time. Run: docker compose -f `"$composeFile`" logs"
}

Write-Sentinel "Sentinel Windows installer starting (dry_run=$DryRun)."
Ensure-Winget
Ensure-Git
Ensure-Docker
if (-not $SkipStart) { Wait-ForDocker }
Sync-Repo
Ensure-EnvFile
Start-SentinelStack
