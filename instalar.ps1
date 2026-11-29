# Instala o ambiente Python (3.12) e baixa o modelo do Ollama. Rode uma vez.
$ErrorActionPreference = "Stop"
Set-Location "$PSScriptRoot\backend"

uv venv --python 3.12 .venv
uv pip install --python .venv -r requirements.txt

if (-not (Test-Path .env)) { Copy-Item .env.example .env }

# Garante que o serviço do Ollama está no ar antes de baixar o modelo
try { Invoke-RestMethod http://127.0.0.1:11434/api/tags -TimeoutSec 3 | Out-Null }
catch { Start-Process ollama -ArgumentList "serve" -WindowStyle Hidden; Start-Sleep 5 }

ollama pull qwen2.5:7b
if ($LASTEXITCODE -ne 0) { throw "Falha ao baixar o modelo do Ollama." }
Write-Host "`nPronto! Agora rode .\iniciar.ps1" -ForegroundColor Green
