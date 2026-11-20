param(
    [string]$Registro,
    [ValidatePattern('^[0-9a-f]{32}$')]
    [string]$CorrelacionId
)

if ([bool]$Registro -ne [bool]$CorrelacionId) {
    throw 'Indica Registro y CorrelacionId juntos.'
}

$ErrorActionPreference = 'Stop'

$compose = @('-p', 'yuma-pay-aws', '-f', (Join-Path $PSScriptRoot 'compose.yml'))
$bucket = 'yuma-pay-auditoria-lab'
$usuario = 'yuma-pay-audit-writer'
$id = [guid]::NewGuid().ToString('N')
$idEvento = if ($CorrelacionId) { $CorrelacionId } else { $id }
$objeto = "eventos/yuma-pay/$idEvento.json"
$temporal = Join-Path ([System.IO.Path]::GetTempPath()) "yuma-aws-$id"
$clave = $null

$variables = @(
    'AWS_CONFIG_FILE', 'AWS_SHARED_CREDENTIALS_FILE',
    'AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY',
    'AWS_SESSION_TOKEN', 'AWS_SECURITY_TOKEN'
)
$anteriores = @{}
foreach ($nombre in $variables) {
    $anteriores[$nombre] = [Environment]::GetEnvironmentVariable($nombre, 'Process')
}

$awsLocal = @(
    '--endpoint-url', 'https://127.0.0.1:8086',
    '--ca-bundle', (Join-Path $temporal 'ca.pem'),
    '--region', 'us-east-1',
    '--no-cli-pager'
)

function Invoke-Admin {
    aws @awsLocal --profile default @args
    if ($LASTEXITCODE -ne 0) {
        throw "Fallo la operacion administrativa de AWS CLI ($LASTEXITCODE)."
    }
}

function Confirmar-Denegacion {
    $ErrorActionPreference = 'Continue'
    $respuesta = aws @awsLocal @args 2>&1
    $codigo = $LASTEXITCODE
    if ($codigo -eq 0 -or ($respuesta -join "`n") -notmatch 'AccessDenied|Forbidden|\(403\)') {
        throw "Se esperaba una denegacion de S3. Respuesta: $respuesta"
    }
}

New-Item -ItemType Directory -Path $temporal | Out-Null
try {
    foreach ($archivo in @('config', 'emulator_credentials', 'ca.pem')) {
        docker compose @compose cp "aws-emulator:/home/emulator/.aws/emulator/9297/$archivo" `
            (Join-Path $temporal $archivo)
        if ($LASTEXITCODE -ne 0) { throw "No se pudo copiar $archivo del emulador." }
    }

    $env:AWS_CONFIG_FILE = Join-Path $temporal 'config'
    $env:AWS_SHARED_CREDENTIALS_FILE = Join-Path $temporal 'emulator_credentials'
    $env:AWS_ACCESS_KEY_ID = $null
    $env:AWS_SECRET_ACCESS_KEY = $null
    $env:AWS_SESSION_TOKEN = $null
    $env:AWS_SECURITY_TOKEN = $null

    $buckets = Invoke-Admin s3api list-buckets --query 'Buckets[].Name' --output json |
        ConvertFrom-Json
    if ($buckets -notcontains $bucket) {
        Invoke-Admin s3api create-bucket --bucket $bucket | Out-Null
    }

    Invoke-Admin s3api put-public-access-block --bucket $bucket `
        --public-access-block-configuration 'BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true'

    $usuarios = Invoke-Admin iam list-users --query 'Users[].UserName' --output json |
        ConvertFrom-Json
    if ($usuarios -notcontains $usuario) {
        Invoke-Admin iam create-user --user-name $usuario | Out-Null
    }

    $politica = Join-Path $PSScriptRoot 'audit-writer-policy.json'
    Invoke-Admin iam put-user-policy --user-name $usuario `
        --policy-name 'YumaPayAuditWriteOnly' --policy-document "file://$politica"

    $evento = Join-Path $temporal 'evento.json'
        if ($Registro) {
        $linea = Get-Content -LiteralPath $Registro -Encoding UTF8 |
            Select-String -SimpleMatch $CorrelacionId |
            ForEach-Object { $_.Line } |
            Where-Object {
                $datos = $_ | ConvertFrom-Json -ErrorAction Stop
                $datos.correlacion_id -ceq $CorrelacionId -and
                    $datos.evento -ceq 'acceso_eventos_denegado'
            } | Select-Object -First 1

        if (-not $linea) { throw 'No se encontro el evento de auditoria solicitado.' }

        [System.IO.File]::WriteAllText($evento, $linea)
        } else {
        @{
            evento = 'acceso_eventos_denegado'
            motivo = 'sesion_ausente_o_invalida'
            estado_http = 401
            correlacion_id = $id
        } | ConvertTo-Json -Compress | Set-Content -LiteralPath $evento -Encoding ascii
    }

    $clave = Invoke-Admin iam create-access-key --user-name $usuario --output json |
        ConvertFrom-Json
    $env:AWS_ACCESS_KEY_ID = $clave.AccessKey.AccessKeyId
    $env:AWS_SECRET_ACCESS_KEY = $clave.AccessKey.SecretAccessKey

    aws @awsLocal s3api put-object --bucket $bucket --key $objeto `
        --body $evento --content-type 'application/json' --query ETag --output text
    if ($LASTEXITCODE -ne 0) { throw 'Fallo la escritura en el prefijo permitido.' }
    Write-Output 'OK: escritura permitida dentro del prefijo'

    Confirmar-Denegacion s3api put-object --bucket $bucket `
        --key "fuera-del-prefijo/$id.json" --body $evento
    Write-Output 'OK: escritura denegada fuera del prefijo'

    Confirmar-Denegacion --no-sign-request s3api head-object --bucket $bucket --key $objeto
    Write-Output 'OK: acceso anonimo denegado'
    $env:AWS_ACCESS_KEY_ID = $null
    $env:AWS_SECRET_ACCESS_KEY = $null
    $descarga = Join-Path $temporal 'descarga.json'

    Invoke-Admin s3api get-object --bucket $bucket --key $objeto $descarga | Out-Null
    if ((Get-FileHash -LiteralPath $evento).Hash -ne (Get-FileHash -LiteralPath $descarga).Hash) {
        throw 'El objeto descargado difiere del evento enviado.'
    }

    Write-Output "OK: contenido verificado en S3. ID: $idEvento"
    Write-Output "Objeto de prueba: s3://$bucket/$objeto"
} finally {
    try {
        $env:AWS_ACCESS_KEY_ID = $null
        $env:AWS_SECRET_ACCESS_KEY = $null
        if ($null -ne $clave) {
            Invoke-Admin iam delete-access-key --user-name $usuario `
                --access-key-id $clave.AccessKey.AccessKeyId
        }
    } finally {
        foreach ($nombre in $variables) {
            [Environment]::SetEnvironmentVariable($nombre, $anteriores[$nombre], 'Process')
        }
        Remove-Item -LiteralPath $temporal -Recurse -Force
    }
}
