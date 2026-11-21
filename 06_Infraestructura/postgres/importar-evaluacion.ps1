param(
    [ValidatePattern('^[a-z][a-z0-9_]*$')]
    [string]$Base = 'yuma_pay'
)

$ErrorActionPreference = 'Stop'
$raiz = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$archivoEnv = Join-Path $env:LOCALAPPDATA 'YumaPay\postgres\postgres.env'
$pg = @('-p', 'yuma-pay-postgres', '--env-file', $archivoEnv,
        '-f', (Join-Path $PSScriptRoot 'compose.yml'))

$id = [guid]::NewGuid().ToString('N')
$temporal = Join-Path ([System.IO.Path]::GetTempPath()) "yuma-csv-$id"
$rutaContenedor = "/tmp/yuma-csv-$id"

New-Item -ItemType Directory -Path $temporal | Out-Null

try {
    docker compose @pg exec -T postgres mkdir -p $rutaContenedor
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo preparar el contenedor.' }

    foreach ($nombre in @('clientes', 'transacciones', 'eventos_app', 'alertas', 'reglas_vigentes', 'diccionario_de_datos')) {
        $origen = Join-Path $raiz "03_Datos/$nombre.csv"
        $copia = Join-Path $temporal "$nombre.csv"
        $contenido = [System.IO.File]::ReadAllText($origen)
        [System.IO.File]::WriteAllText($copia, $contenido, [System.Text.UTF8Encoding]::new($false))

        docker compose @pg cp $copia "postgres:$rutaContenedor/$nombre.csv"
        if ($LASTEXITCODE -ne 0) { throw "No se pudo copiar $nombre.csv." }
    }

    $rutaSql = Join-Path $PSScriptRoot 'importar-evaluacion.sql'
    $sql = [System.IO.File]::ReadAllText($rutaSql).Replace("'/datos/", "'$rutaContenedor/")
    $sql | docker compose @pg exec -T postgres psql -X -v ON_ERROR_STOP=1 -U yuma_admin -d $Base
    if ($LASTEXITCODE -ne 0) { throw 'Fallo la importacion de evaluacion.' }
} finally {
    try {
        docker compose @pg exec -T postgres rm -rf -- $rutaContenedor
        if ($LASTEXITCODE -ne 0) { Write-Warning 'No se pudo limpiar la copia temporal del contenedor.' }
    } finally {
        Remove-Item -LiteralPath $temporal -Recurse -Force
    }
}
