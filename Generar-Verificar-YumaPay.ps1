[CmdletBinding()]
param(
    [string]$Base = 'yuma_entrega_real_19a9a50b7d0f433ab22597d2fd1c0aad',
    [guid]$Evento
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$prueba = Join-Path $PSScriptRoot 'tests\probar_recuperacion_auditoria.ps1'
$postgres = 'yuma-pay-postgres-postgres-1'
$manager = 'single-node-wazuh.manager-1'
$soloVerificar = $PSBoundParameters.ContainsKey('Evento')

if (-not $soloVerificar -and -not (Test-Path -LiteralPath $prueba -PathType Leaf)) {
    throw "No existe la prueba en: $prueba"
}

foreach ($contenedor in @($postgres, $manager)) {
    $activo = docker inspect --format '{{.State.Running}}' $contenedor
    if ($LASTEXITCODE -ne 0 -or $activo -ne 'true') {
        throw "El contenedor $contenedor no esta activo. Abre Iniciar-YumaPay.cmd."
    }
}

$escritorio = [Environment]::GetFolderPath('Desktop')
$carpeta = Join-Path $escritorio ("YumaPay-Evidencia-" + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
New-Item -ItemType Directory -Path $carpeta | Out-Null
Write-Host "Evidencia: $carpeta"

if ($soloVerificar) {
    $id = $Evento.ToString()
} else {
    $registro = Join-Path $carpeta 'prueba-yuma-pay.txt'
    Push-Location -LiteralPath $PSScriptRoot
    try {
        & $prueba -BaseBoveda $Base | Tee-Object -FilePath $registro
    } catch {
        Add-Content -LiteralPath $registro -Value $_.ToString()
        throw "La prueba se detuvo: $($_.Exception.Message). Revisa $registro por si ya hay un ID."
    } finally {
        Pop-Location
    }

    $salida = Get-Content -LiteralPath $registro -Raw
    $entrega = [regex]::Match(
        $salida,
        'OK:\s*entrega autom[a\u00e1]tica a Wazuh y S3\.\s*ID:\s*([0-9a-fA-F-]{36})'
    )
    if (-not $entrega.Success) {
        throw "Falta la confirmacion de entrega. Revisa $registro antes de repetir la prueba."
    }
    $id = ([guid]$entrega.Groups[1].Value).ToString()
}

Write-Host "ID DEL EVENTO: $id"
$id | Set-Content -LiteralPath (Join-Path $carpeta 'evento-id.txt')

$sql = @"
SELECT id_evento AS correlacion_id, wazuh_entregado_en, s3_entregado_en
FROM operacion.eventos_cancelacion
WHERE id_evento = '$id'::uuid;
"@
$filas = @($sql | docker exec -i $postgres psql -X -At -P 'null=PENDIENTE' `
    -v ON_ERROR_STOP=1 -U yuma_admin -d $Base)

if ($LASTEXITCODE -ne 0) { throw "Fallo la consulta a PostgreSQL en $Base." }
if ($filas.Count -ne 1) { throw "No se encontro una fila para $id en $Base." }

'correlacion_id|wazuh_entregado_en|s3_entregado_en', $filas[0] |
    Tee-Object -FilePath (Join-Path $carpeta 'postgres.txt')

if ($filas[0] -match 'PENDIENTE') {
    Write-Warning 'PostgreSQL muestra una entrega pendiente.'
}

$alertas = @()
for ($i = 0; $i -lt 15; $i++) {
    $lineas = docker exec $manager grep -F $id /var/ossec/logs/alerts/alerts.json
    $codigo = $LASTEXITCODE
    if ($codigo -notin @(0, 1)) { throw "Fallo la lectura de alertas de Wazuh: $codigo." }

    $alertas = @($lineas | ForEach-Object { $_ | ConvertFrom-Json } |
        Where-Object { $_.rule.id -eq '100511' -and $_.data.correlacion_id -eq $id })
    if ($alertas.Count -gt 0) { break }
    if ($i -lt 14) { Start-Sleep -Seconds 2 }
}

if ($alertas.Count -gt 0) {
    ConvertTo-Json -InputObject $alertas -Depth 30 |
        Set-Content -LiteralPath (Join-Path $carpeta 'alertas-wazuh-100511.json') -Encoding UTF8
    Write-Host "OK: Wazuh registro $($alertas.Count) alerta(s) 100511 con ese ID."
} else {
    Write-Warning 'La alerta no aparece en el archivo actual. Busca el ID en el panel.'
}
Write-Host ('Filtro Wazuh: rule.id: "100511" AND data.correlacion_id: "{0}"' -f $id)
