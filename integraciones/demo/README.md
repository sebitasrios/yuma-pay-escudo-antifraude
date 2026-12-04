# Integración antifraude de Yuma Pay

El sandbox consulta un proveedor de riesgo antes de reservar fondos. Los modos `puntaje`, `categoria` y `opa` usan formatos distintos y comparten la política de decisión de Yuma Pay. Un rechazo o desafío interno se conserva. Una señal externa alta o una respuesta externa inválida o ausente convierte una aprobación interna en `desafiar`.

PostgreSQL confirma la decisión antes de que la API intente notificar a Node-RED. El webhook es de mejor esfuerzo. Un reintento puede generar otro mensaje con el mismo `correlacion_id`, mientras PostgreSQL conserva una sola reserva.

## Requisitos de la demo

- Docker Desktop en modo Linux y el laboratorio Yuma Pay en ejecución.
- Base aislada `yuma_pagos_46b2324d0e50` con las migraciones de pagos y el rol `yuma_pagos_api`.
- Configuración local de PostgreSQL en `%LOCALAPPDATA%\YumaPay\postgres\postgres.env`.
- Imagen local `python:3.12-slim`. El contenedor de prueba instala sus dependencias al ejecutarse.

## Arrancar OPA y Node-RED

Desde PowerShell en la raíz del repositorio, si los contenedores de la demo ya existen pero están detenidos, usa `docker start yuma-opa-demo yuma-nodered-demo`. Para crearlos por primera vez:

```powershell
$carpeta = (Resolve-Path '.\integraciones\demo').Path
$opa = 'openpolicyagent/opa@sha256:d24fee2e4c408789ea6ebea47c32e818a0ce0c3385dd87f27cc1f5d575526cb1'
$nodered = 'nodered/node-red@sha256:3622786c15b6f57f61bf1d0ece59d06a18b742c5c8955f588d189b6bee8dc97d'

docker run -d --name yuma-opa-demo -p 127.0.0.1:18102:8181 `
    --mount "type=bind,source=$carpeta,target=/politicas,readonly" `
    $opa run --server --addr=0.0.0.0:8181 /politicas/riesgo.rego

docker run -d --name yuma-nodered-demo -p 127.0.0.1:18103:1880 `
    --mount "type=bind,source=$carpeta\flows.json,target=/data/flows.json,readonly" `
    $nodered
```

Para probar los simuladores, inicia un comando en cada ventana de PowerShell y deja ambas abiertas:

```powershell
python -B .\integraciones\demo\proveedor_puntaje.py proveedor --token demo-yuma-local
python -B .\integraciones\demo\proveedor_categoria.py
```

## Ejecutar las pruebas

```powershell
.\integraciones\demo\Probar-Integracion-Pagos.ps1 -Proveedor opa
.\integraciones\demo\Probar-Integracion-Pagos.ps1 -Proveedor puntaje
.\integraciones\demo\Probar-Integracion-Pagos.ps1 -Proveedor categoria
.\integraciones\demo\Probar-Integracion-Pagos.ps1 -Proveedor caido
```

Cada ejecución crea una cuenta sintética en la base aislada. Con los tres proveedores disponibles, el caso de riesgo alto deja 500.000 COP y cero reservas. El caso de riesgo bajo deja 480.400 COP y una reserva, incluso con reintento. En el modo `caido`, ambos casos dejan 500.000 COP y cero reservas.

Comprueba que Node-RED muestre el mismo identificador que la API. En el modo `caido`, debe aparecer `proveedor_no_disponible`. `HTTP_ms` mide la duración de la solicitud completa de laboratorio.
