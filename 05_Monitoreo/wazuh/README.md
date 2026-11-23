# Auditoría de Yuma Pay con Wazuh

Yuma Pay deniega el acceso a los eventos del cliente y escribe un evento JSON.
Wazuh recoge el evento y genera una alerta con el mismo `correlacion_id`
que devuelve la API. La regla `100510`, de nivel `5`, se verificó con
Wazuh 4.14.10 en Docker Desktop.

## Configuración del laboratorio

1. En el despliegue de nodo único de Wazuh, copia `compose.yuma-audit.yml`
   y `yuma_pay_rules.xml` a la carpeta `single-node`. Crea allí
   `yuma-pay-logs`. Mantén el panel publicado solo en `127.0.0.1:8443`.
2. Haz una copia de `config/wazuh_cluster/wazuh_manager.conf` y añade este
   bloque dentro de `<ossec_config>`:

   ```xml
   <localfile>
     <log_format>json</log_format>
     <location>/yuma-pay-logs/auditoria.jsonl</location>
   </localfile>
  <localfile>
    <log_format>json</log_format>
    <location>/yuma-pay-logs/cancelaciones.jsonl</location>
  </localfile>
   ```

3. Desde la raíz de Yuma Pay, inicia el sandbox y redirige su salida de
   error al archivo `auditoria.jsonl` del laboratorio. Ajusta la ruta si
   tu carpeta es distinta. `2>>` agrega líneas al registro existente.

   ```powershell
   cmd.exe /d /c '.venv\Scripts\python.exe 04_Sandbox_API\mock_api.py --puerto 18763 2>> D:\GitHub\wazuh-docker-yuma-lab\single-node\yuma-pay-logs\auditoria.jsonl'
   ```

4. Desde otra terminal, en `single-node`, aplica el override de auditoría
   junto con la configuración base y el override local de puertos:

   ```powershell
   $archivos = @('-f', 'docker-compose.yml', '-f', 'compose.yuma-local.yml', '-f', 'compose.yuma-audit.yml')
   docker compose @archivos config --quiet
   docker compose @archivos up -d --no-deps wazuh.manager
   docker compose @archivos exec -T wazuh.manager /var/ossec/bin/wazuh-control status
   ```

## Comprobar la alerta

Con `wazuh-logcollector` y `wazuh-analysisd` activos, genera un acceso sin sesión:

```powershell
curl.exe -i http://127.0.0.1:18763/v1/clientes/C00001/eventos
```

La API debe devolver HTTP 401 y un `correlacion_id`. En **Threat Hunting >
Events**, filtra por `rule.id: 100510` y confirma que `data.correlacion_id`
coincida con el ID de la respuesta. El registro usa una plantilla de ruta
y excluye el token y el identificador real del cliente.

Los registros, certificados y credenciales se quedan en el laboratorio local.

## Comprobar la alerta de cancelación

Con el publicador en ejecución, corre desde la raíz de Yuma Pay
`tests/probar_recuperacion_auditoria.ps1` con `-BaseBoveda` apuntando a la
base de demostración. Busca el ID que imprime la prueba con la regla
`100511` y `data.correlacion_id`. Incluye la hora de publicación en el
filtro de tiempo.

La lectura de `cancelaciones.jsonl` y la alerta `100511` se verificaron
en un manager Wazuh 4.14.10 nuevo y aislado. El dashboard se utilizó en
el despliegue existente.
