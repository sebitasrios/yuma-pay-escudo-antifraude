# Evaluación antifraude en PostgreSQL

Este laboratorio importa los seis CSV sintéticos de `03_Datos` y vuelve a
ejecutar las reglas originales de `linea_base.py` sobre los datos leídos
desde PostgreSQL. Requiere Docker Desktop con contenedores Linux, Docker
Compose, PowerShell y un entorno Python. La prueba se verificó con
PostgreSQL 17 y pandas 2.3.3.

## Arrancar y ejecutar

Desde la raíz del repositorio y con tu entorno Python activo:

```powershell
$local = Join-Path $env:LOCALAPPDATA 'YumaPay\postgres'
New-Item -ItemType Directory -Path $local -Force | Out-Null
$archivoEnv = Join-Path $local 'postgres.env'

if (-not (Test-Path -LiteralPath $archivoEnv)) {
    $clave = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    "YUMA_POSTGRES_PASSWORD=$clave" |
        Set-Content -LiteralPath $archivoEnv -Encoding ascii
    Remove-Variable clave
}

python -m pip install pandas==2.3.3
if ($LASTEXITCODE -ne 0) { throw 'Fallo la instalacion de pandas.' }

$pg = @('-p', 'yuma-pay-postgres', '--env-file', $archivoEnv,
        '-f', '06_Infraestructura/postgres/compose.yml')
docker compose @pg up -d --wait
if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL no pudo iniciar.' }

& '.\06_Infraestructura\postgres\importar-evaluacion.ps1'
python '06_Infraestructura/postgres/verificar-linea-base.py'
if ($LASTEXITCODE -ne 0) { throw 'Fallo la verificacion de la linea base.' }
```

El importador crea `evaluacion` en una sola transacción y conserva los CSV
originales. Valida los encabezados sobre copias UTF-8 sin BOM. Si el esquema
ya existe, ejecuta solo el verificador. Para repetir la carga, crea una base
vacía y usa `-Base` en el importador y `--base` en el verificador.

## Resultado esperado

| Indicador | Línea base |
|---|---:|
| Transacciones | 120.972 |
| Alertas recalculadas | 9.687 |
| Casos de fraude alertados | 62,6 % |
| Alertas sobre operaciones legítimas | 89,0 % |

El verificador termina con `OK: PostgreSQL reproduce la linea base de Yuma Pay`.
La contraseña queda fuera del repositorio y PostgreSQL se usa dentro de
Docker, sin publicar un puerto en Windows.

Este laboratorio cubre la evaluación histórica. La persistencia de cuentas,
reservas y estados de recuperación se incorporará en el esquema `operacion`.

## Persistencia de la bóveda

Con PostgreSQL en ejecución y `$pg` definido como en la sección anterior,
crea una base de prueba y aplica el esquema `operacion`:

```powershell
$basePrueba = "yuma_pay_boveda_$(Get-Date -Format 'yyyyMMddHHmmss')"

docker compose @pg exec -T postgres createdb -U yuma_admin --maintenance-db=yuma_pay $basePrueba
if ($LASTEXITCODE -ne 0) { throw 'No se pudo crear la base de prueba.' }

foreach ($nombre in @('crear-operacion.sql', 'reservar-fondos.sql', 'cancelar-reserva.sql', 'permisos-boveda.sql', 'eventos-cancelacion.sql')) {
    Get-Content -LiteralPath "06_Infraestructura/postgres/$nombre" -Raw |
        docker compose @pg exec -T postgres psql -X -v ON_ERROR_STOP=1 -U yuma_admin -d $basePrueba
    if ($LASTEXITCODE -ne 0) { throw "Fallo al aplicar $nombre." }
}

python '06_Infraestructura/postgres/probar-boveda.py' $basePrueba
if ($LASTEXITCODE -ne 0) { throw 'Fallo la prueba de la boveda.' }
```

La prueba comprueba la reserva única ante reintentos, el bloqueo de nuevas
reservas tras reconectar y la competencia entre dos conexiones por el mismo
saldo. En una comprobación adicional se reinició el contenedor y se verificó
que la misma cuenta conservó 300.000 COP disponibles, 200.000 COP reservados
y el estado de recuperación.

La prueba activa la recuperación directamente en la base. La API todavía
usa el módulo de bóveda en memoria.
