param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^yuma_pay_boveda_[0-9]+$')]
    [string]$Base
)

$ErrorActionPreference = 'Stop'
$raiz = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$archivoEnv = Join-Path $env:LOCALAPPDATA 'YumaPay\postgres\postgres.env'
$compose = Join-Path $raiz '06_Infraestructura/postgres/compose.yml'
$pg = @('-p', 'yuma-pay-postgres', '--env-file', $archivoEnv, '-f', $compose)

$contenedor = docker compose @pg ps --status running -q postgres
if ($LASTEXITCODE -ne 0 -or -not $contenedor) {
    throw 'No se encontro PostgreSQL en ejecucion. Inicia el contenedor del laboratorio.'
}

docker run --rm --network "container:$contenedor" --env-file $archivoEnv `
    --env "YUMA_BOVEDA_TEST_DB=$Base" --env YUMA_BOVEDA_API_PASSWORD --env PYTHONDONTWRITEBYTECODE=1 `
    --mount "type=bind,source=$raiz,target=/proyecto,readonly" python:3.12-slim `
    sh -c 'python -m pip install --quiet ''psycopg[binary]>=3.2,<4'' && python /proyecto/tests/test_cancelacion_http_postgres.py'

if ($LASTEXITCODE -ne 0) { throw 'Fallo la prueba HTTP con PostgreSQL.' }
