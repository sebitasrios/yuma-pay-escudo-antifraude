param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^yuma_entrega_[a-z0-9_]+$')]
    [string]$BaseBoveda
)

$ErrorActionPreference = 'Stop'
$base = $BaseBoveda
$publicador = 'yuma-pay-publicador-lab'
$archivoEnv = Join-Path $env:LOCALAPPDATA 'YumaPay\postgres\postgres.env'
$pg = @('-p', 'yuma-pay-postgres', '--env-file', $archivoEnv,
        '-f', '06_Infraestructura/postgres/compose.yml')

function Invoke-YumaDemoSql([string]$sql) {
    $salida = $sql | docker compose @pg exec -T postgres `
        psql -X -Atq -v ON_ERROR_STOP=1 -U yuma_admin -d $base
    if ($LASTEXITCODE -ne 0) { throw 'Fallo la consulta en la base de demostracion.' }
    $salida
}

$instaladas = Invoke-YumaDemoSql @'
SELECT to_regprocedure('operacion.reservar_fondos(text,text,bigint)') IS NOT NULL,
       to_regprocedure('operacion.cancelar_reserva(text,text)') IS NOT NULL;
'@

if ($instaladas -notin @('f|f', 'f|t', 't|f', 't|t')) {
    throw "Estado inesperado de las funciones: $instaladas"
}

$reservarInstalada, $cancelarInstalada = $instaladas -split '\|'
$dirSql = '06_Infraestructura/postgres'

if ($reservarInstalada -eq 'f') {
    Invoke-YumaDemoSql (Get-Content -LiteralPath "$dirSql/reservar-fondos.sql" -Raw)
}
if ($cancelarInstalada -eq 'f') {
    Invoke-YumaDemoSql (Get-Content -LiteralPath "$dirSql/cancelar-reserva.sql" -Raw)
}
Invoke-YumaDemoSql (Get-Content -LiteralPath "$dirSql/permisos-boveda.sql" -Raw)
Write-Output 'OK: funciones y permisos de la boveda instalados en la base de demostracion'

$cuenta = 'demo-cierre-' + [guid]::NewGuid().ToString('N')
$operacion = 'demo-cancelacion'

$consulta = @"
SELECT e.id_evento, e.monto_cop,
       e.wazuh_entregado_en IS NOT NULL,
       e.s3_entregado_en IS NOT NULL
FROM operacion.eventos_cancelacion e
JOIN operacion.cuentas c USING (id_cuenta)
JOIN operacion.reservas r USING (id_cuenta, id_operacion)
WHERE e.id_cuenta = '$cuenta'
  AND e.id_operacion = '$operacion'
  AND c.saldo_disponible_cop = 500000
  AND c.en_recuperacion
  AND r.estado = 'cancelada';
"@

docker stop $publicador | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'No se pudo detener el publicador.' }

try {
    Invoke-YumaDemoSql @"
BEGIN;
INSERT INTO operacion.cuentas (id_cuenta, saldo_disponible_cop)
VALUES ('$cuenta', 500000);

SELECT operacion.reservar_fondos('$cuenta', '$operacion', 200000::bigint);
UPDATE operacion.cuentas SET en_recuperacion = true WHERE id_cuenta = '$cuenta';
SELECT operacion.cancelar_reserva('$cuenta', '$operacion');
SELECT operacion.cancelar_reserva('$cuenta', '$operacion');
COMMIT;
"@ | Out-Null

    $pendientes = @(Invoke-YumaDemoSql $consulta)
    if ($pendientes.Count -ne 1 -or
        $pendientes[0] -notmatch '^([a-f0-9-]{36})\|200000\|f\|f$') {
        throw 'Se esperaba una devolucion y un solo evento pendiente.'
    }
    $idEvento = $Matches[1]
    Write-Output "OK: una devolucion y un evento pendiente. ID: $idEvento"
} finally {
    docker start $publicador | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo volver a iniciar el publicador.' }
}

$estado = $null
for ($intento = 0; $intento -lt 20; $intento++) {
    $estado = Invoke-YumaDemoSql $consulta
    if ($estado -eq "$idEvento|200000|t|t") { break }
    Start-Sleep -Seconds 3
}

if ($estado -ne "$idEvento|200000|t|t") {
    docker logs --tail 20 $publicador
    throw "El publicador no confirmo ambos destinos. Estado: $estado"
}

Write-Output "OK: entrega automatica a Wazuh y S3. ID: $idEvento"
Write-Output "Objeto esperado: s3://yuma-pay-auditoria-lab/eventos/yuma-pay/cancelaciones/$idEvento.json"
