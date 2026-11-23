param([switch]$Configurar)

$ErrorActionPreference = 'Stop'
$local = Join-Path $env:LOCALAPPDATA 'YumaPay\auditoria-lab'
$archivoConfig = Join-Path $local 'configuracion-local.json'
$archivoClave = Join-Path $local 'postgres-publicador.xml'
$supervisor = Join-Path $PSScriptRoot 'supervisar_auditoria_lab.ps1'

function Validar-Configuracion($datos) {
    if ($datos.BaseBoveda -notmatch '^yuma_entrega_[a-z0-9_]+$') {
        throw 'La base de demostracion debe tener un nombre como yuma_entrega_demo.'
    }
    if (-not $datos.LogsWazuh -or -not (Test-Path -LiteralPath (
        Join-Path $datos.LogsWazuh 'cancelaciones.jsonl'
    ) -PathType Leaf)) {
        throw 'No se encontro cancelaciones.jsonl en la carpeta de Wazuh.'
    }
    if (-not $datos.RespaldoInicial -or
        -not (Test-Path -LiteralPath $datos.RespaldoInicial -PathType Container)) {
        throw 'No se encontro la carpeta del respaldo inicial.'
    }
}

if ($Configurar -or -not (Test-Path -LiteralPath $archivoConfig -PathType Leaf)) {
    Write-Host 'Configuracion local de Yuma Pay'
    $datos = [pscustomobject]@{
        BaseBoveda = (Read-Host 'Nombre de la base de demostracion').Trim()
        LogsWazuh = (Read-Host 'Ruta absoluta de la carpeta de logs de Wazuh').Trim().Trim('"')
        RespaldoInicial = (Read-Host 'Ruta absoluta del respaldo inicial verificado').Trim().Trim('"')
    }
    Validar-Configuracion $datos

    $datos.LogsWazuh = (Resolve-Path -LiteralPath $datos.LogsWazuh).Path
    $datos.RespaldoInicial = (Resolve-Path -LiteralPath $datos.RespaldoInicial).Path
    New-Item -ItemType Directory -Path $local -Force | Out-Null

    if ($Configurar -or -not (Test-Path -LiteralPath $archivoClave -PathType Leaf)) {
        $clave = Read-Host 'Clave de yuma_publicador_login' -AsSecureString
        if ($clave.Length -eq 0) { throw 'La clave esta vacia.' }
        try {
            $clave | Export-Clixml -LiteralPath $archivoClave
        } finally {
            $clave.Dispose()
        }
    }

    $datos | ConvertTo-Json | Set-Content -LiteralPath $archivoConfig -Encoding utf8
    Write-Host 'OK: configuracion local guardada.'
}

$datos = Get-Content -LiteralPath $archivoConfig -Raw | ConvertFrom-Json
Validar-Configuracion $datos
if (-not (Test-Path -LiteralPath $archivoClave -PathType Leaf)) {
    throw 'Falta la credencial protegida. Ejecuta este script con -Configurar.'
}

$pwsh = Join-Path $PSHOME 'powershell.exe'
& $pwsh -NoProfile -NonInteractive -File $supervisor `
    -BaseBoveda $datos.BaseBoveda `
    -LogsWazuh $datos.LogsWazuh `
    -RespaldoInicial $datos.RespaldoInicial
exit $LASTEXITCODE
