param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^yuma_entrega_[a-z0-9_]+$')]
    [string]$BaseBoveda,

    [Parameter(Mandatory = $true)]
    [string]$DirectorioLogsWazuh,

    [string]$RespaldoS3,

    [SecureString]$ClavePostgres
)

$ErrorActionPreference = 'Stop'

$raiz = (Get-Location).Path
$base = $BaseBoveda
$imagen = 'yuma-pay-auditoria:lab'
$monitor = 'yuma-pay-monitor-lab'
$publicador = 'yuma-pay-publicador-lab'
$emulador = 'yuma-pay-aws-aws-emulator-1'
$usuarioS3 = 'yuma-pay-audit-writer'
$logs = (Resolve-Path -LiteralPath $DirectorioLogsWazuh -ErrorAction Stop).Path
$local = Join-Path $env:LOCALAPPDATA 'YumaPay\auditoria-lab'

foreach ($archivo in @(
    '05_Monitoreo/Dockerfile.auditoria',
    '05_Monitoreo/publicar_cancelaciones.py',
    '05_Monitoreo/monitorear_entregas.py',
    '05_Monitoreo/ejecutar_publicador_lab.py',
    '06_Infraestructura/postgres/estado-entregas-cancelacion.sql'
)) {
    if (-not (Test-Path -LiteralPath $archivo -PathType Leaf)) {
        throw "Falta $archivo. Ejecuta desde la raiz del repositorio y revisa la rama."
    }
}
if (-not (Test-Path -LiteralPath (Join-Path $logs 'cancelaciones.jsonl') -PathType Leaf)) {
    throw 'Falta cancelaciones.jsonl en la carpeta que recoge Wazuh.'
}

$existentes = @(docker ps -a --format '{{.Names}}')
if ($LASTEXITCODE -ne 0) { throw 'No se pudo consultar Docker.' }
if ($existentes -contains $monitor -or $existentes -contains $publicador) {
    throw 'Ya existe un contenedor de auditoria. Revisa docker ps -a antes de repetir.'
}

$imagenLocal = docker image ls --quiet --filter "reference=$imagen"
if ($LASTEXITCODE -ne 0) { throw 'No se pudo consultar la imagen.' }
if (-not $imagenLocal) {
    docker build -t $imagen -f 05_Monitoreo/Dockerfile.auditoria 05_Monitoreo
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo construir la imagen de auditoria.' }
}

$clave = $ClavePostgres
if ($null -eq $clave) {
    $clave = Read-Host 'Clave actual de yuma_publicador_login' -AsSecureString
}
if ($clave.Length -eq 0) { throw 'La clave no puede estar vacia.' }

$variablesAws = @(
    'AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY',
    'AWS_SESSION_TOKEN', 'AWS_SECURITY_TOKEN'
)
$variables = @('PGPASSWORD', 'AWS_CONFIG_FILE', 'AWS_SHARED_CREDENTIALS_FILE') + $variablesAws
$anteriores = @{}
foreach ($nombre in $variables) {
    $anteriores[$nombre] = [Environment]::GetEnvironmentVariable($nombre, 'Process')
}

function Limpiar-ClavesYumaAws {
    foreach ($nombre in $variablesAws) {
        [Environment]::SetEnvironmentVariable($nombre, $null, 'Process')
    }
}

function Confirmar-ReinicioYuma($nombre, $marca) {
    $desde = [DateTimeOffset]::UtcNow.ToString('o')
    docker restart $nombre | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "No se pudo reiniciar $nombre." }

    $salida = @()
    for ($i = 0; $i -lt 20; $i++) {
        $preferencia = $ErrorActionPreference
        try {
            $ErrorActionPreference = 'Continue'
            $salida = @(docker logs --since $desde --tail 20 $nombre 2>&1)
            $codigo = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $preferencia
        }

        if ($codigo -ne 0) { throw "No se pudo leer el registro de $nombre." }
        if (($salida -join "`n").Contains($marca)) {
            $salida | ForEach-Object { $_.ToString() }
            Write-Output "OK: $nombre recuperado tras reinicio"
            return
        }
        Start-Sleep -Seconds 2
    }

    $salida | ForEach-Object { $_.ToString() }
    throw "No se confirmo un ciclo sano de $nombre tras reinicio."
}

$temporal = $null
$idClave = $null
$iniciados = @()

try {
    $puntero = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($clave)
    try {
        $env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($puntero)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($puntero)
    }

    $conexion = @(
        '--network', 'yuma-pay-postgres_default',
        '--env', 'PGPASSWORD',
        '--env', 'PGHOST=postgres',
        '--env', 'PGUSER=yuma_publicador_login',
        '--env', "PGDATABASE=$base",
        '--mount', "type=bind,source=$raiz,target=/proyecto,readonly"
    )

    docker run --rm @conexion $imagen python -B `
        /proyecto/05_Monitoreo/publicar_cancelaciones.py --verificar-estado

    $codigo = $LASTEXITCODE
    if ($codigo -notin @(0, 2)) {
        throw "La verificacion previa devolvio $codigo. Todavia no se creo ninguna clave de S3."
    }
    Write-Output 'OK: monitor verificado con la credencial del arranque'

    New-Item -ItemType Directory -Path $local -Force | Out-Null
    $temporal = Join-Path ([System.IO.Path]::GetTempPath()) `
        ('yuma-auditoria-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $temporal | Out-Null

    foreach ($archivo in @('config', 'emulator_credentials', 'ca.pem')) {
        docker cp "${emulador}:/home/emulator/.aws/emulator/9297/$archivo" `
            (Join-Path $temporal $archivo)
        if ($LASTEXITCODE -ne 0) { throw "No se pudo copiar $archivo del emulador." }
    }

    $ca = Join-Path $local 'ca.pem'
    Copy-Item -LiteralPath (Join-Path $temporal 'ca.pem') -Destination $ca -Force
    $env:AWS_CONFIG_FILE = Join-Path $temporal 'config'
    $env:AWS_SHARED_CREDENTIALS_FILE = Join-Path $temporal 'emulator_credentials'
    Limpiar-ClavesYumaAws

    $awsLab = @(
        '--profile', 'default',
        '--endpoint-url', 'https://127.0.0.1:8086',
        '--ca-bundle', $ca,
        '--region', 'us-east-1',
        '--no-cli-pager'
    )

    if ($RespaldoS3) {
        $origen = (Resolve-Path -LiteralPath $RespaldoS3).ProviderPath
        $origen = $origen.TrimEnd('\', '/')
        $archivos = @(Get-ChildItem -LiteralPath $origen -File -Recurse)
        if ($archivos.Count -eq 0) { throw 'El respaldo de S3 esta vacio.' }

        $bucket = 'yuma-pay-auditoria-lab'
        $prefijo = 'eventos/yuma-pay/'
        $politica = Join-Path $raiz '06_Infraestructura/aws-emulator/audit-writer-policy.json'

        function Invoke-AwsRestauracionYuma {
            aws @awsLab @args
            if ($LASTEXITCODE -ne 0) {
                throw "Fallo AWS Emulator durante la restauracion: $($args[0]) $($args[1])"
            }
        }

        $buckets = Invoke-AwsRestauracionYuma s3api list-buckets `
            --query 'Buckets[].Name' --output json | ConvertFrom-Json
        if ($buckets -notcontains $bucket) {
            Invoke-AwsRestauracionYuma s3api create-bucket --bucket $bucket | Out-Null
        }

        Invoke-AwsRestauracionYuma s3api put-public-access-block --bucket $bucket `
            --public-access-block-configuration `
            'BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true' |
            Out-Null

        $usuarios = Invoke-AwsRestauracionYuma iam list-users `
            --query 'Users[].UserName' --output json | ConvertFrom-Json
        if ($usuarios -notcontains $usuarioS3) {
            Invoke-AwsRestauracionYuma iam create-user --user-name $usuarioS3 | Out-Null
        }

        Invoke-AwsRestauracionYuma iam put-user-policy --user-name $usuarioS3 `
            --policy-name YumaPayAuditWriteOnly --policy-document "file://$politica" |
            Out-Null

        $claves = Invoke-AwsRestauracionYuma s3api list-objects-v2 --bucket $bucket `
            --prefix $prefijo --query 'Contents[].Key' --output json | ConvertFrom-Json

        $verificacion = Join-Path $temporal 'objeto-verificado.json'
        foreach ($archivo in $archivos) {
            $relativa = $archivo.FullName.Substring($origen.Length + 1).Replace('\', '/')
            $clave = "$prefijo$relativa"

            if ($claves -cnotcontains $clave) {
                Invoke-AwsRestauracionYuma s3api put-object --bucket $bucket --key $clave `
                    --body $archivo.FullName --content-type application/json | Out-Null
            }

            Invoke-AwsRestauracionYuma s3api get-object --bucket $bucket `
                --key $clave $verificacion | Out-Null

            $hashOriginal = (Get-FileHash -LiteralPath $archivo.FullName -Algorithm SHA256).Hash
            $hashRemoto = (Get-FileHash -LiteralPath $verificacion -Algorithm SHA256).Hash
            if ($hashOriginal -cne $hashRemoto) {
                throw "El objeto en S3 difiere del respaldo: $clave"
            }
        }

        Write-Output "OK: $($archivos.Count) objetos verificados en S3 por SHA-256."
    }

    $respuesta = aws @awsLab iam create-access-key --user-name $usuarioS3 --output json
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo crear la clave del escritor en AWS Emulator.' }

    $claveS3 = ($respuesta | ConvertFrom-Json).AccessKey
    $idClave = $claveS3.AccessKeyId
    if (-not $idClave -or -not $claveS3.SecretAccessKey) {
        throw 'AWS Emulator no devolvio una credencial completa.'
    }
    $env:AWS_ACCESS_KEY_ID = $idClave
    $env:AWS_SECRET_ACCESS_KEY = $claveS3.SecretAccessKey
    Remove-Variable respuesta, claveS3

    $persistencia = @(
        '--restart', 'unless-stopped',
        '--log-driver', 'json-file',
        '--log-opt', 'max-size=5m',
        '--log-opt', 'max-file=2'
    )

    docker run -d --name $monitor @persistencia @conexion $imagen `
        python -B -u /proyecto/05_Monitoreo/monitorear_entregas.py
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo iniciar el monitor.' }
    $iniciados += $monitor

    docker run -d --name $publicador @persistencia @conexion `
        --network yuma-pay-aws_default `
        --env AWS_ACCESS_KEY_ID --env AWS_SECRET_ACCESS_KEY `
        --env AWS_DEFAULT_REGION=us-east-1 --env AWS_EC2_METADATA_DISABLED=true `
        --mount "type=bind,source=$ca,target=/certificados/ca.pem,readonly" `
        --mount "type=bind,source=$logs,target=/wazuh-logs" `
        $imagen python -B -u /proyecto/05_Monitoreo/ejecutar_publicador_lab.py
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo iniciar el publicador.' }
    $iniciados += $publicador

    Confirmar-ReinicioYuma $monitor 'monitor: codigo=0'
    Confirmar-ReinicioYuma $publicador 'publicador: codigo=0'

    $idClave | Set-Content -LiteralPath (Join-Path $local 's3-access-key-id.txt') -Encoding ascii
} catch {
    foreach ($nombre in $iniciados) {
        docker rm -f $nombre | Out-Null
    }
    if ($idClave) {
        Limpiar-ClavesYumaAws
        aws @awsLab iam delete-access-key --user-name $usuarioS3 --access-key-id $idClave
        if ($LASTEXITCODE -ne 0) {
            Write-Warning "No se pudo revocar la clave de laboratorio $idClave."
        }
    }
    throw
} finally {
    foreach ($nombre in $variables) {
        [Environment]::SetEnvironmentVariable($nombre, $anteriores[$nombre], 'Process')
    }
    if ($temporal -and (Test-Path -LiteralPath $temporal)) {
        Remove-Item -LiteralPath $temporal -Recurse -Force
    }
}

docker ps --filter "name=$monitor" --filter "name=$publicador" `
    --format 'table {{.Names}}\t{{.Status}}'

git diff --check
if ($LASTEXITCODE -ne 0) { throw 'Revisa el diff.' }
git status --short --branch --untracked-files=all
