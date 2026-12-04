param(
    [string]$Evento,
    [string]$Base = 'yuma_entrega_real_19a9a50b7d0f433ab22597d2fd1c0aad'
)

$ErrorActionPreference = 'Stop'

if (-not $Evento) {
    $Evento = Read-Host 'Pega el ID DEL EVENTO'
}

$id = [guid]::Empty
if (-not [guid]::TryParse($Evento.Trim(), [ref]$id)) {
    throw 'El ID no es valido. Copia solo el identificador del evento.'
}

$sql = @"
SELECT id_evento AS correlacion_id,
       wazuh_entregado_en,
       s3_entregado_en
FROM operacion.eventos_cancelacion
WHERE id_evento = '$id'::uuid;
"@

$filas = @($sql | docker exec -i yuma-pay-postgres-postgres-1 `
    psql -X -At -P 'null=PENDIENTE' -v ON_ERROR_STOP=1 -U yuma_admin -d $Base)
$codigo = $LASTEXITCODE

if ($codigo -ne 0) {
    throw "Fallo la consulta a PostgreSQL. Codigo: $codigo."
}
if ($filas.Count -eq 0) {
    throw "El evento $id no aparece en la base $Base."
}

$campos = $filas[0] -split '\|'
[pscustomobject]@{
    correlacion_id     = $campos[0]
    wazuh_entregado_en = $campos[1]
    s3_entregado_en    = $campos[2]
} | Format-List

if ($campos[1] -eq 'PENDIENTE' -or $campos[2] -eq 'PENDIENTE') {
    Write-Warning 'El evento existe y tiene al menos una entrega pendiente.'
} else {
    Write-Host 'OK: evento y ambas marcas de entrega verificados en PostgreSQL.'
}
