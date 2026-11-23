param(
    [Parameter(Mandatory = $true)][string]$BaseBoveda,
    [Parameter(Mandatory = $true)][string]$LogsWazuh,
    [Parameter(Mandatory = $true)][string]$RespaldoInicial
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)

$local = Join-Path $env:LOCALAPPDATA 'YumaPay\auditoria-lab'
$estado = Join-Path $local 'arranque-verificado.txt'
$ultimo = Join-Path $local 'ultimo-arranque.log'
$ultimoFallo = Join-Path $local 'ultimo-fallo.log'
$emulador = 'yuma-pay-aws-aws-emulator-1'
$postgres = 'yuma-pay-postgres-postgres-1'
$monitor = 'yuma-pay-monitor-lab'
$publicador = 'yuma-pay-publicador-lab'
$origenCA = '/home/emulator/.aws/emulator/9297/ca.pem'
$copia = $null

function Esperar-Yuma([string]$nombre, [int]$segundos, [scriptblock]$prueba) {
    $hasta = [DateTime]::UtcNow.AddSeconds($segundos)
    do {
        if (& $prueba) { return }
        Start-Sleep -Seconds 3
    } while ([DateTime]::UtcNow -lt $hasta)
    throw "Tiempo agotado: $nombre"
}

function Iniciar-Yuma([string]$nombre) {
    $activo = docker inspect --format '{{.State.Running}}' $nombre
    if ($LASTEXITCODE -ne 0) { throw "Falta el contenedor existente $nombre." }
    if ($activo -ne 'true') {
        docker start $nombre | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "No se pudo iniciar $nombre." }
    }
}

function Probar-DockerYuma {
    $ErrorActionPreference = 'Continue'
    $tipo = docker info --format '{{.OSType}}' 2>$null
    return ($LASTEXITCODE -eq 0 -and $tipo -eq 'linux')
}

function Prueba-CicloYuma([string]$nombre, [string]$mensaje) {
    $ErrorActionPreference = 'Continue'
    $lineas = @(docker logs --since 120s --tail 30 $nombre 2>&1)
    if ($LASTEXITCODE -ne 0) { return $false }
    $ciclos = @($lineas | ForEach-Object { $_.ToString() } |
        Where-Object { $_ -match '^(monitor|publicador): codigo=\d+\s*$' })
    return ($ciclos.Count -gt 0 -and $ciclos[-1].Trim() -eq $mensaje)
}

Start-Transcript -LiteralPath $ultimo -Force | Out-Null
$fallo = $null
try {
    if (-not (Probar-DockerYuma)) {
        $desktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
        Start-Process -FilePath $desktop
        Esperar-Yuma 'motor Linux de Docker' 120 { Probar-DockerYuma }
    }
    Write-Output 'OK: Docker Linux.'

    foreach ($nombre in @(
        $postgres, 'single-node-wazuh.indexer-1', 'single-node-wazuh.manager-1',
        'single-node-wazuh.dashboard-1', $emulador
    )) {
        Iniciar-Yuma $nombre
    }

    Esperar-Yuma 'PostgreSQL' 60 {
        docker exec $postgres pg_isready -h 127.0.0.1 -U yuma_admin -d yuma_pay | Out-Null
        $LASTEXITCODE -eq 0
    }

    Esperar-Yuma 'recolector de Wazuh' 90 {
        $salida = docker exec 'single-node-wazuh.manager-1' /var/ossec/bin/wazuh-control status
        ($salida -join "`n") -match '(?m)^[ \t]*wazuh-logcollector is running\b'
    }

    Esperar-Yuma 'certificado del emulador' 45 {
        docker exec $emulador test -s $origenCA
        $LASTEXITCODE -eq 0
    }
    $huella = docker exec $emulador sha256sum $origenCA
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo identificar la CA del emulador.' }
    $generacion = ($huella -split '\s+')[0]
    if ($generacion -notmatch '^[0-9a-f]{64}$') { throw 'Huella de CA inesperada.' }

    $existentes = @(docker ps -a --format '{{.Names}}')
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo consultar los contenedores.' }
    $anterior = if (Test-Path -LiteralPath $estado) {
        (Get-Content -LiteralPath $estado -Raw).Trim()
    }
    $recuperar = $anterior -ne $generacion -or
        $existentes -notcontains $monitor -or $existentes -notcontains $publicador

    if ($recuperar) {
        Write-Output 'Recuperando S3 y los procesos de auditoria.'
        $clave = Import-Clixml -LiteralPath (Join-Path $local 'postgres-publicador.xml')
        if ($clave -isnot [SecureString] -or $clave.Length -eq 0) {
            throw 'La credencial protegida de PostgreSQL no es valida.'
        }

        $marca = [guid]::NewGuid().ToString('N').Substring(0, 8)
        $copia = Join-Path $local "restauracion-$marca"
        New-Item -ItemType Directory -Path $copia | Out-Null
        $renombrados = @{}
        $detenidos = @()

        try {
            foreach ($nombre in @($publicador, $monitor)) {
                if ($existentes -notcontains $nombre) { continue }
                docker stop $nombre | Out-Null
                if ($LASTEXITCODE -ne 0) { throw "No se pudo detener $nombre." }
                $detenidos += $nombre
                $reserva = "$nombre-anterior-$marca"
                docker rename $nombre $reserva
                if ($LASTEXITCODE -ne 0) { throw "No se pudo conservar $nombre." }
                $renombrados[$nombre] = $reserva
            }

            foreach ($origen in @($RespaldoInicial, (Join-Path $LogsWazuh 'respaldo-s3'))) {
                if (-not (Test-Path -LiteralPath $origen -PathType Container)) { continue }
                $origen = (Resolve-Path -LiteralPath $origen).Path.TrimEnd('\', '/')
                foreach ($archivo in Get-ChildItem -LiteralPath $origen -File -Recurse -Filter '*.json') {
                    $destino = Join-Path $copia $archivo.FullName.Substring($origen.Length + 1)
                    if (Test-Path -LiteralPath $destino -PathType Leaf) {
                        if ((Get-FileHash -LiteralPath $destino).Hash -ne
                            (Get-FileHash -LiteralPath $archivo.FullName).Hash) {
                            throw "Los respaldos difieren para $($archivo.Name)."
                        }
                    } else {
                        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $destino) |
                            Out-Null
                        Copy-Item -LiteralPath $archivo.FullName -Destination $destino
                    }
                }
            }

            & (Join-Path $PSScriptRoot 'iniciar_auditoria_lab.ps1') `
                -BaseBoveda $BaseBoveda -DirectorioLogsWazuh $LogsWazuh `
                -RespaldoS3 $copia -ClavePostgres $clave
            if ($LASTEXITCODE -ne 0) { throw 'El lanzador de auditoria devolvio un error.' }
        } catch {
            foreach ($nombre in $detenidos) {
                if ($renombrados.ContainsKey($nombre)) {
                    docker rename $renombrados[$nombre] $nombre
                    if ($LASTEXITCODE -ne 0) { continue }
                }
                docker start $nombre | Out-Null
            }
            throw
        }
    } else {
        Iniciar-Yuma $monitor
        Iniciar-Yuma $publicador
        Write-Output 'CA conocida. Se reutilizan los contenedores y la credencial.'
    }

    Esperar-Yuma 'ciclo sano del monitor' 60 {
        Prueba-CicloYuma $monitor 'monitor: codigo=0'
    }
    Esperar-Yuma 'ciclo sano del publicador' 60 {
        Prueba-CicloYuma $publicador 'publicador: codigo=0'
    }

    Set-Content -LiteralPath $estado -Value $generacion -Encoding ascii
    Write-Output 'OK: arranque y ciclos de auditoria verificados.'
} catch {
    $fallo = $_
    Write-Output "ERROR: $($_.Exception.Message)"
} finally {
    if ($copia -and (Test-Path -LiteralPath $copia)) {
        Remove-Item -LiteralPath $copia -Recurse -Force -ErrorAction SilentlyContinue
    }
    Stop-Transcript | Out-Null
}

if ($fallo) {
    Copy-Item -LiteralPath $ultimo -Destination $ultimoFallo -Force
    exit 1
}
exit 0