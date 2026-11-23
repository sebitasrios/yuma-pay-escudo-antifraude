# Yuma Pay · Paquete del caso de estudio «Escudo Yuma»

Yuma Pay S.A. es una **organización ficticia** creada para una hackatón. Su nombre, sus cifras,
sus clientes y sus datos son inventados; ningún registro corresponde a una persona real.

Contacto del reto: John Mazo, CISO · Jmazo@yumapay.online · www.yumapay.online

## Qué hay en cada carpeta

| Carpeta o archivo | Contenido |
| --- | --- |
| `Caso_de_estudio_Yuma_Pay.docx` | El caso para los equipos: problema, modalidades de fraude, arquitectura, datos, línea base, entregables y criterios. |
| `01_Formulario/` | Formulario del reto empresarial diligenciado (Word). |
| `02_Arquitectura/` | `Yuma_Pay_Arquitectura.drawio` con cuatro páginas editables y su vista previa en PNG. |
| `03_Datos/` | Datos sintéticos en CSV, reglas vigentes, diccionario de datos y `linea_base.py`. |
| `04_Sandbox_API/` | `openapi.yaml` y `mock_api.py`, una API simulada que entrega transacciones y califica las decisiones. |
| `05_Marca/` | Logo e ícono de Yuma Pay en SVG y PNG. |
| `06_Sitio_web/` | `index.html`: sitio de demostración con ingreso, panel del cliente, panel del analista y 10 clientes de prueba. |
| `00_Organizadores/` | Programas que generan los datos, los diagramas y los documentos. **No lo compartas con los equipos**: muestra cómo se simuló el fraude. |

## Arquitectura (draw.io)

Abre `02_Arquitectura/Yuma_Pay_Arquitectura.drawio` en <https://app.diagrams.net> (Archivo → Abrir desde → Dispositivo)
o en draw.io de escritorio. Páginas:

1. Arquitectura actual: el fraude se evalúa después de autorizar.
2. Arquitectura objetivo: Escudo Yuma decide antes de autorizar.
3. Flujo de autorización de una transferencia.
4. Proceso actual de gestión de alertas y reclamaciones.

Las imágenes de `vista_previa/` son una referencia rápida; el archivo editable es el `.drawio`.

## Datos

Periodo: 1 de mayo a 31 de octubre de 2026. CSV en UTF-8 separados por comas.
En Excel en español usa Datos → Desde texto/CSV y elige la coma como delimitador.

| Archivo | Filas | Contenido |
| --- | ---: | --- |
| `transacciones.csv` | 120.972 | Operaciones con la etiqueta `es_fraude` y su modalidad |
| `clientes.csv` | 6.000 | Datos anónimos del cliente y marca de cuenta mula |
| `eventos_app.csv` | 48.281 | Inicios de sesión, dispositivos, cambios de clave y de SIM |
| `alertas.csv` | 9.687 | Alertas del motor actual y decisión del analista |
| `reglas_vigentes.csv` | 12 | Reglas del motor actual |
| `diccionario_de_datos.csv` | 51 | Descripción de cada campo |

La muestra está enriquecida: el 1,41 % de las operaciones son fraude (1.704), mucho más que en la operación real.

### Línea base

```bash
pip install pandas
python 03_Datos/linea_base.py
```

Resultado en la muestra: 9.687 alertas, 89,0 % de falsos positivos, 62,6 % de las operaciones de fraude alertadas
(después de autorizadas) y 85,4 % del monto de fraude alertado.

## Sandbox de la API

```bash
python 04_Sandbox_API/mock_api.py            # http://localhost:8080
curl "http://localhost:8080/v1/transacciones/siguiente?cantidad=5"
curl -X POST http://localhost:8080/v1/decisiones -H "Content-Type: application/json" \
     -d '{"id_transaccion":"T00000001","decision":"aprobar","puntaje":0.03,"razones":["operación habitual"]}'
curl http://localhost:8080/v1/metricas
```

Solo necesita Python 3.9 o superior. La especificación completa está en `openapi.yaml`.

## Sitio de demostración

Abre `06_Sitio_web/index.html` en el navegador o súbelo a tu alojamiento. Es un solo archivo, sin dependencias.
Todo ocurre en el navegador: no envía ni guarda datos, y al recargar vuelve al estado inicial.

- **Clientes de prueba:** celulares 300 000 0001 a 300 000 0010; la clave de cada uno aparece en la pantalla de ingreso.
- **Analista:** usuario `analista`, clave `2026`.
- **Para provocar una retención:** envía plata a la llave reportada 300 999 0000, o activa las señales en «Seguridad».

La franja amarilla «Simulación para hackatón» y el aviso del pie de página deben quedarse: evitan que alguien
confunda la demostración con un servicio financiero real o escriba en ella datos verdaderos.

## Regenerar todo (organizadores)

```bash
pip install pandas numpy && npm install docx
python 00_Organizadores/generar_datos.py          # datos (semilla fija, resultado reproducible)
python 00_Organizadores/generar_diagramas.py      # draw.io
node 00_Organizadores/construir_formulario.js 01_Formulario/Reto_empresarial_Yuma_Pay.docx
node 00_Organizadores/construir_caso.js           # caso de estudio
```

## Demostración de Yuma Pay

Yuma Pay reúne tres controles para demostrar cómo respondería ante una
cuenta comprometida: proteger el acceso a datos, contener las operaciones
y conservar evidencia para investigar.

### 1. Demuestra la recuperación de la bóveda

Desde la raíz del repositorio, ejecuta:

```powershell
python -m unittest discover -s tests -p test_vault_recovery_flow.py -v
```

La prueba simula una reserva de 200.000 COP. Al iniciar la recuperación,
las sesiones anteriores pierden acceso y se bloquean las nuevas reservas.
La cancelación autorizada devuelve el importe una sola vez y los bloqueos
siguen activos. Otra cuenta conserva su acceso. Espera `Ran 1 test` y `OK`.

### 2. Genera y localiza un evento en Wazuh

Sigue la [guía del laboratorio Wazuh](05_Monitoreo/wazuh/README.md) para
levantar el sandbox en el puerto 18763 con el registro de auditoría activo.
Desde otra terminal, ejecuta:

```powershell
curl.exe -i http://127.0.0.1:18763/v1/clientes/C00001/eventos
```

La API devuelve HTTP 401 y un `correlacion_id`. En **Threat Hunting → Events**,
filtra `data.correlacion_id` por ese valor y confirma la regla `100510`.
Yuma Pay aplica el bloqueo y Wazuh permite rastrear el incidente.

### 3. Archiva ese mismo evento en S3

Sigue la [guía del laboratorio S3](06_Infraestructura/aws-emulator/README.md)
para levantar el emulador y exportar el evento de `auditoria.jsonl` con el
mismo `correlacion_id`. El script verifica que el objeto descargado coincide
con el registro original y que el acceso anónimo está denegado.

La demostración queda completa cuando el mismo ID aparece en la respuesta
de la API, en la alerta de Wazuh y en el objeto del bucket privado.

### Pendientes del proyecto

- [ ] Repetir la demostración en otro PC desde un clon limpio.
- [ ] Configurar un certificado HTTPS de confianza para el panel local de Wazuh.
- [ ] Persistir reservas y estados de recuperación en una base de datos.
- [ ] Integrar la bóveda con la autorización y el envío al proveedor de pagos.
- [ ] Automatizar el archivado de eventos si el despliegue lo requiere.

La bóveda actual usa fondos simulados y estado en memoria. La exportación
a S3 se ejecuta bajo demanda contra AWS Emulator.

## Ejecutar Yuma Pay en Windows

Yuma Pay es un laboratorio con datos sintéticos. Después de clonar el repositorio, puedes probar el sandbox por sí solo o preparar el laboratorio completo de recuperación y auditoría.

### 1. Probar la API local

Desde la raíz del clon, con Git y Python 3.12 o posterior instalados:

```powershell
py -3 -m venv .venv
& .\.venv\Scripts\python.exe -B .\04_Sandbox_API\mock_api.py --puerto 8080
```

En otra ventana de PowerShell:

```powershell
Invoke-RestMethod 'http://127.0.0.1:8080/v1/salud'
Invoke-RestMethod 'http://127.0.0.1:8080/v1/transacciones/siguiente?cantidad=5'
```

Consulta el [contrato OpenAPI](04_Sandbox_API/openapi.yaml) para enviar decisiones y revisar métricas. La [guía antifraude](03_Datos/README-antifraude.md) explica el modo de observación y las pruebas de carga.

### 2. Preparar el laboratorio de auditoría

Instala Docker Desktop con WSL 2, Docker Compose v2 y AWS CLI v2.
Ejecuta los comandos desde la raíz del clon. Comprueba que
`docker info --format '{{.OSType}}'` devuelve `linux`.

#### PostgreSQL

Sigue la [guía de PostgreSQL](06_Infraestructura/postgres/README.md)
para preparar `postgres.env` fuera del repositorio e iniciar el proyecto
`yuma-pay-postgres`. Con el contenedor en ejecución, crea una base nueva
de demostración y aplica las migraciones en este orden:

~~~powershell
$ErrorActionPreference = 'Stop'
$base = 'yuma_entrega_demo'
$postgres = 'yuma-pay-postgres-postgres-1'
$infra = '06_Infraestructura/postgres'
$migraciones = @(
    'crear-operacion.sql',
    'reservar-fondos.sql',
    'cancelar-reserva.sql',
    'permisos-boveda.sql',
    'eventos-cancelacion.sql',
    'entregas-eventos-cancelacion.sql',
    'reservas-entregas-cancelacion.sql',
    'senales-antifraude.sql',
    'autorizar-pago.sql',
    'resultado-autorizar-pago.sql'
)

docker exec $postgres createdb -U yuma_admin --maintenance-db=yuma_pay $base
if ($LASTEXITCODE -ne 0) { throw 'No se pudo crear la base de demostracion.' }

foreach ($nombre in $migraciones) {
    Get-Content -LiteralPath "$infra/$nombre" -Raw |
        docker exec -i $postgres psql -X -v ON_ERROR_STOP=1 -U yuma_admin -d $base
    if ($LASTEXITCODE -ne 0) { throw "Fallo la migracion $nombre." }
}

Get-Content -LiteralPath '.\tests\probar_autorizacion_pago.sql' -Raw |
    docker exec -i $postgres psql -X -v ON_ERROR_STOP=1 -U yuma_admin -d $base
if ($LASTEXITCODE -ne 0) { throw 'Fallo la prueba SQL de pagos.' }
~~~

La prueba revierte sus datos con `ROLLBACK`. Si trabajas con una base
existente, revisa las migraciones aplicadas antes de ejecutar las pendientes.

Abre `psql` como administrador del laboratorio:

~~~powershell
docker exec -it $postgres psql -X -U yuma_admin -d $base
~~~

Dentro de `psql`, prepara la cuenta del publicador:

~~~sql
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'yuma_publicador_login') THEN
        CREATE ROLE yuma_publicador_login LOGIN;
    END IF;
END;
$$;
GRANT yuma_publicador_auditoria TO yuma_publicador_login;
~~~

Si el usuario es nuevo, asigna una contraseña con
`\password yuma_publicador_login`. Sal con `\q`. Mantén las credenciales
fuera de Git. Para habilitar la ruta HTTP de pagos, sigue la
[guía antifraude](03_Datos/README-antifraude.md).

#### Wazuh

Prepara el despliegue de nodo único siguiendo la
[guía de Wazuh](05_Monitoreo/wazuh/README.md) y aplica su override
de auditoría. Crea ambos archivos JSONL en la carpeta local montada:

| Ruta en el manager | Regla |
| --- | --- |
| `/yuma-pay-logs/auditoria.jsonl` | `100510`, acceso a eventos sin sesión |
| `/yuma-pay-logs/cancelaciones.jsonl` | `100511`, cancelación de reserva |

Comprueba que `wazuh-logcollector` y `wazuh-analysisd` estén activos.
El publicador necesita escribir en la carpeta local y Wazuh debe poder
leerla. Conserva los nombres de contenedor del despliegue de referencia
si vas a usar el supervisor.

#### AWS Emulator y primer respaldo

Inicia el emulador y prepara el bucket privado y el usuario escritor.
Consulta la [guía de AWS Emulator](06_Infraestructura/aws-emulator/README.md)
para los detalles de TLS y permisos.

~~~powershell
docker compose -p yuma-pay-aws -f .\06_Infraestructura\aws-emulator\compose.yml up -d --build
if ($LASTEXITCODE -ne 0) { throw 'No se pudo iniciar el emulador.' }

& .\06_Infraestructura\aws-emulator\probar-auditoria.ps1
~~~

Con PostgreSQL, Wazuh y el emulador disponibles, inicia el publicador:

~~~powershell
$logs = Read-Host 'Ruta local de la carpeta montada en Wazuh'
& .\05_Monitoreo\iniciar_auditoria_lab.ps1 -BaseBoveda $base -DirectorioLogsWazuh $logs
~~~

Ejecuta la cancelación de verificación del paso 3. Cuando se confirme S3,
el publicador habrá guardado el JSON en `respaldo-s3` dentro de la carpeta
de logs. Verifica la copia y usa **la carpeta `respaldo-s3`** como respaldo
inicial al configurar `Iniciar-YumaPay.cmd`.

### 3. Verificar una cancelación de prueba

Ejecuta una vez en la base de demostración:

```powershell
& .\tests\probar_recuperacion_auditoria.ps1 -BaseBoveda $base
```

La prueba debe confirmar una sola devolución y un ID entregado a Wazuh y S3. Busca ese ID en Wazuh con la regla `100511` y en `s3://yuma-pay-auditoria-lab/eventos/yuma-pay/cancelaciones/<ID>.json`. Si tu revisión incluye el respaldo automático, verifica también `respaldo-s3\cancelaciones\<ID>.json` dentro de la carpeta local de logs. Al comparar el respaldo con el objeto descargado de S3, ambos deben tener el mismo SHA-256.

### 4. Recuperar el laboratorio y trabajar bajo demanda

AWS Emulator guarda el estado en memoria. Después de reiniciarlo, cambian la CA y las credenciales, y hay que preparar de nuevo el bucket y el escritor. En una revisión que incluya `-RespaldoS3`, el lanzador puede restaurar los objetos desde una copia local y crear una clave nueva. Los nombres de los contenedores del monitor y del publicador deben estar libres para volver a ejecutar el lanzador.

En el equipo de referencia, `Abrir-YumaPay-Lab.cmd` llama al supervisor local cuando se necesita el laboratorio. Ese acceso usa las rutas y la credencial protegida de ese PC. Para usar el supervisor en otro equipo, primero aprovisiona el laboratorio, configura sus rutas y guarda la credencial bajo la cuenta de Windows que lo ejecutará. Mantén las credenciales, los respaldos y las configuraciones específicas del equipo fuera de Git.

#### Lanzador configurable en Windows

Despu?s de aprovisionar PostgreSQL, Wazuh y AWS Emulator, abre
[Iniciar-YumaPay.cmd](Iniciar-YumaPay.cmd) desde el Explorador. La primera
ejecuci?n solicita el nombre de la base de demostraci?n, la ruta de los
logs de Wazuh y la carpeta del respaldo inicial verificado. Si todav?a
falta la credencial local del publicador, solicita su contrase?a y la
guarda protegida bajo tu cuenta de Windows.

Las siguientes aperturas reutilizan la configuraci?n y muestran
**OK: laboratorio listo.** al terminar. Si cambias de base, de rutas o
de contrase?a, ejecuta desde la ra?z:

~~~powershell
cmd.exe /d /c .\Iniciar-YumaPay.cmd -Configurar
~~~

La configuraci?n y los registros quedan en la carpeta local de Yuma Pay
bajo LOCALAPPDATA. El lanzador se ejecuta bajo demanda. Ante un fallo,
revisa el mensaje de la consola y el registro del supervisor.

| Si aparece | Revisa |
| --- | --- |
| Docker no responde | Ejecuta `docker info --format '{{.OSType}}'` y comprueba el estado de Docker Desktop y WSL. |
| `SSLError` en S3 | Comprueba que el publicador use la CA vigente del emulador. Mantén la verificación TLS. |
| `AccessDenied` en S3 tras reiniciar | Verifica que exista el escritor y que su clave siga activa. |
| La alerta no aparece en Wazuh | Revisa `cancelaciones.jsonl`, el recolector, la regla `100511` y el intervalo de búsqueda. |

### Validación desde un clon limpio

Desde un clon limpio se verificaron la API básica, las diez migraciones
sobre una base nueva, la prueba SQL de pagos y la autenticación con una
credencial nueva del publicador. El código del clon publicó una cancelación
en un AWS Emulator recién aprovisionado. El objeto descargado de S3 y el
respaldo local coincidieron por SHA-256.

Un manager Wazuh recién creado leyó el mismo evento y generó la alerta
`100511`. La prueba reutilizó el servidor PostgreSQL existente y validó el
manager por separado. Queda por probar la instalación simultánea de todos
los servicios en otro equipo.
