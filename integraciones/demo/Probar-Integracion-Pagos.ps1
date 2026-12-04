[CmdletBinding()]
param(
    [ValidateSet('opa', 'puntaje', 'categoria', 'caido')]
    [string]$Proveedor = 'opa'
)

$ErrorActionPreference = 'Stop'
$raiz = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$postgres = 'yuma-pay-postgres-postgres-1'
$base = 'yuma_pagos_46b2324d0e50'
$archivoEnv = Join-Path $env:LOCALAPPDATA 'YumaPay\postgres\postgres.env'
if (-not (Test-Path -LiteralPath $archivoEnv -PathType Leaf)) {
    throw "Falta la configuracion local de PostgreSQL: $archivoEnv"
}

$montaje = "type=bind,source=$raiz,target=/proyecto,readonly"
$desde = [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')

docker run --rm --pull=never --network "container:$postgres" `
    --env-file $archivoEnv `
    --env "YUMA_PRUEBA_DB=$base" `
    --env "YUMA_PRUEBA_PROVEEDOR=$Proveedor" `
    --mount $montaje python:3.12-slim `
    sh -c 'python -m pip install --quiet --no-cache-dir --disable-pip-version-check --root-user-action=ignore ''psycopg[binary]>=3.2,<4'' ''pandas>=2.2,<3'' && python -uB /proyecto/integraciones/demo/probar_integracion_pagos.py'

if ($LASTEXITCODE -ne 0) { throw "Fallo la prueba del proveedor $Proveedor." }

Write-Host "`n--- Decisiones recibidas por Node-RED ---"
docker logs --since $desde --tail 60 yuma-nodered-demo
if ($LASTEXITCODE -ne 0) { throw 'No se pudieron consultar los mensajes de Node-RED.' }
