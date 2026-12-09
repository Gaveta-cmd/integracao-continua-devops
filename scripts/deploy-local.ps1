<#
.SYNOPSIS
  Implanta no ambiente local (Docker Compose) a imagem publicada pelo CD.

.DESCRIPTION
  Baixa do GHCR a imagem com a tag pedida e recria somente o que mudou.
  Com -Observar fica verificando: quando o pipeline publicar uma imagem nova,
  ela entra no ar sozinha e o dashboard do Grafana passa a mostra-la.
  O PC nao precisa receber nenhuma conexao de fora.

.EXAMPLE
  .\scripts\deploy-local.ps1 -Observar          # acompanha a branch main
  .\scripts\deploy-local.ps1 -Tag 1.1.0         # volta para a versao 1.1.0
#>
param(
    [string]$Tag = "main",
    [switch]$Observar,
    [int]$Intervalo = 15
)

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not (Test-Path ".env")) {
    throw "Crie o arquivo .env a partir do .env.example antes de continuar."
}

$env:REGISTRY_IMAGE = "ghcr.io/gaveta-cmd/integracao-continua-devops"
$env:IMAGE_TAG = $Tag

function Atualizar {
    docker compose pull --quiet app
    if ($LASTEXITCODE -ne 0) { Write-Warning "nao consegui baixar a tag $Tag"; return }
    # Sem redirecionar a saida de erro: no Windows PowerShell 5.1 isso, junto
    # com ErrorActionPreference=Stop, transforma o progresso do Docker em erro.
    docker compose up -d --no-build --quiet-pull
    if ($LASTEXITCODE -ne 0) { Write-Warning "falha ao subir o ambiente"; return }
    foreach ($tentativa in 1..15) {
        try {
            $info = Invoke-RestMethod "http://127.0.0.1:8080/api/info" -TimeoutSec 2
            $versao = $info.versao
            if (-not $versao) { $versao = "sem metricas (imagem anterior a 1.1.0)" }
            Write-Host ("{0}  no ar: versao {1}" -f (Get-Date -Format "HH:mm:ss"), $versao)
            return
        } catch { Start-Sleep -Seconds 1 }
    }
    Write-Warning "a aplicacao nao respondeu em 15s (veja: docker compose logs app)"
}

Atualizar
while ($Observar) {
    Start-Sleep -Seconds $Intervalo
    Atualizar
}
