# Sobe o FocoDoc em http://localhost:8000 e no domínio fixo https://focodoc.com.br
# Use .\iniciar.ps1 -ApenasLocal caso queira rodar somente sem túnel externo.
param(
    [switch]$Tunel,
    [switch]$ApenasLocal
)
$ErrorActionPreference = "Stop"

# Garante que ferramentas instaladas via winget estejam no PATH
$env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')

Set-Location "$PSScriptRoot\backend"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

# Garante que o Ollama está rodando
try { Invoke-RestMethod http://127.0.0.1:11434/api/tags -TimeoutSec 3 | Out-Null }
catch {
    Write-Host "Iniciando o servico do Ollama..." -ForegroundColor Yellow
    Start-Process ollama -ArgumentList "serve" -WindowStyle Hidden
    Start-Sleep 4
}

$cfProc = $null
$cfConfig = "$HOME\.cloudflared\config.yml"
$usarTunel = (-not $ApenasLocal) -and ($Tunel -or (Test-Path $cfConfig))

# Impede o Windows de entrar em suspensão enquanto o servidor estiver aberto com túnel
$awakeHelper = @"
using System;
using System.Runtime.InteropServices;
public static class PowerKeepAwake {
    [DllImport("kernel32.dll")]
    public static extern uint SetThreadExecutionState(uint esFlags);
}
"@

try {
    if ($usarTunel) {
        if (-not ([System.Management.Automation.PSTypeName]'PowerKeepAwake').Type) {
            Add-Type -TypeDefinition $awakeHelper
        }
        [void][PowerKeepAwake]::SetThreadExecutionState(2147483649)

        New-Item -ItemType Directory -Force -Path data | Out-Null
        $logOut = "$PWD\data\tunel_out.log"
        $logErr = "$PWD\data\tunel_err.log"
        Remove-Item $logOut, $logErr -ErrorAction SilentlyContinue

        if (Test-Path $cfConfig) {
            Write-Host "Conectando tunel permanente https://focodoc.com.br ..." -ForegroundColor Cyan
            $cfProc = Start-Process cloudflared -ArgumentList "tunnel", "--no-autoupdate", "--config", $cfConfig, "run", "focodoc" `
                -RedirectStandardOutput $logOut -RedirectStandardError $logErr -NoNewWindow -PassThru
            Start-Sleep -Seconds 3
            $publicUrl = "https://focodoc.com.br"
        } else {
            Write-Host "Abrindo tunel temporario HTTPS na Cloudflare..." -ForegroundColor Cyan
            $cfProc = Start-Process cloudflared -ArgumentList "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:8000" `
                -RedirectStandardOutput $logOut -RedirectStandardError $logErr -NoNewWindow -PassThru
            $publicUrl = $null
            for ($i = 0; $i -lt 30; $i++) {
                Start-Sleep -Milliseconds 500
                $combined = ""
                if (Test-Path $logErr) { $combined += (Get-Content $logErr -Raw -ErrorAction SilentlyContinue) }
                if (Test-Path $logOut) { $combined += (Get-Content $logOut -Raw -ErrorAction SilentlyContinue) }
                if ($combined -match '(https://[a-z0-9-]+\.trycloudflare\.com)') {
                    $publicUrl = $Matches[1]
                    break
                }
            }
        }

        Write-Host ""
        Write-Host "==================================================================" -ForegroundColor Green
        Write-Host "  FOCODOC ONLINE (Suspensao do Windows bloqueada automaticamente)" -ForegroundColor Green
        Write-Host "==================================================================" -ForegroundColor Green
        Write-Host "  Local (neste PC):   http://localhost:8000"
        if ($publicUrl) {
            Set-Content -Path "data\ultimo_link_tunel.txt" -Value "Dominio oficial: $publicUrl" -Encoding utf8
            Write-Host "  Dominio Oficial:    $publicUrl" -ForegroundColor Cyan
            Write-Host "  Alternativo (www):  https://www.focodoc.com.br" -ForegroundColor Cyan
        }
        Write-Host "==================================================================" -ForegroundColor Green
        Write-Host ""
    }

    .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
}
finally {
    if ($cfProc -and -not $cfProc.HasExited) {
        Stop-Process -Id $cfProc.Id -Force -ErrorAction SilentlyContinue
    }
    if ($usarTunel -and ([System.Management.Automation.PSTypeName]'PowerKeepAwake').Type) {
        [void][PowerKeepAwake]::SetThreadExecutionState(2147483648)
    }
}
