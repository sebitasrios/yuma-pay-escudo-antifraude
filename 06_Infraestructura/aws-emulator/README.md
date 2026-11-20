# Laboratorio de auditoría S3 de Yuma Pay

Esta demo usa AWS Emulator 1.0.345 y un evento sintético. Requiere Docker
Desktop con contenedores Linux, Docker Compose, AWS CLI y PowerShell. La
primera construcción descarga la imagen base y el paquete x86-64 del emulador.

## Arrancar y probar

Desde la raíz de este repositorio:

```powershell
$compose = @('-p', 'yuma-pay-aws', '-f', '06_Infraestructura/aws-emulator/compose.yml')
docker compose @compose up -d --build
docker compose @compose exec -T aws-emulator aws-emulator --version
& '.\06_Infraestructura\aws-emulator\probar-auditoria.ps1'
```

El endpoint se publica solo en `https://127.0.0.1:8086`. El script toma
el certificado y las credenciales vigentes del contenedor, configura el
bucket privado y aplica la política de escritura. Las credenciales
temporales quedan fuera del repositorio.

## Resultado esperado

- `OK: escritura permitida dentro del prefijo`
- `OK: escritura denegada fuera del prefijo`
- `OK: acceso anonimo denegado`

El objeto sintético queda disponible para inspección en el emulador.
El script prueba S3 e IAM en el laboratorio. La API de Yuma Pay todavía
no envía sus eventos a este bucket.

## Detener la demo

```powershell
docker compose @compose stop
```

El emulador mantiene sus recursos en memoria. Tras reiniciarlo, vuelve
a ejecutar el script para recrear la configuración y repetir las pruebas.

## Exportar un evento del sandbox

Con el sandbox escribiendo en `auditoria.jsonl` y Wazuh recogiendo ese
archivo, genera una consulta sin sesión y usa el `correlacion_id` de la
respuesta HTTP 401. Desde la raíz de Yuma Pay, ejecuta:

```powershell
& '.\06_Infraestructura\aws-emulator\probar-auditoria.ps1' `
    -Registro 'C:\ruta\al\laboratorio\yuma-pay-logs\auditoria.jsonl' `
    -CorrelacionId '<id-devuelto-por-la-api>'
```

Usa el archivo de auditoría generado por el sandbox. El script sube el JSON
bajo `eventos/yuma-pay/<id>.json` con la identidad restringida y verifica
el contenido descargado. En Wazuh, busca el mismo ID en
`data.correlacion_id` y comprueba que la alerta corresponda a la regla `100510`.

La exportación se ejecuta por separado de la petición HTTP. El script sin
parámetros sigue disponible para la demo con un evento sintético.