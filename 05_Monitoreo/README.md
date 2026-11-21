# Auditoría operativa de Yuma Pay

Ejecuta los comandos desde la raíz del repositorio. El flujo usa datos
simulados y una base de laboratorio cuyo nombre empieza por `yuma_entrega_`.

## Preparación

1. Levanta PostgreSQL y AWS Emulator con sus guías en `06_Infraestructura/`.
   Usa los proyectos Compose `yuma-pay-postgres` y `yuma-pay-aws`.
2. En una base vacía, aplica estos SQL como administrador y en este orden:
   `crear-operacion.sql`, `reservar-fondos.sql`, `cancelar-reserva.sql`,
   `permisos-boveda.sql`, `eventos-cancelacion.sql`,
   `entregas-eventos-cancelacion.sql` y `reservas-entregas-cancelacion.sql`.
3. Configura `yuma_publicador_login` en PostgreSQL con una contraseña local
   y la membresía en `yuma_publicador_auditoria`. La aplicación y el
   publicador usan credenciales distintas.
4. Configura Wazuh según `05_Monitoreo/wazuh/README.md`. Instala las reglas
   del repositorio y añade `cancelaciones.jsonl` como archivo JSON de
   entrada en `/yuma-pay-logs`. Crea el archivo en la carpeta montada.
5. Prepara en AWS Emulator el bucket privado `yuma-pay-auditoria-lab`
   y el usuario `yuma-pay-audit-writer` con permiso `s3:PutObject` sobre
   `eventos/yuma-pay/*`. El arranque crea una clave para ese usuario y
   verifica TLS con el certificado del emulador.

## Arranque y prueba

```powershell
$base = 'yuma_entrega_demo'
$logs = 'C:\ruta\al\laboratorio\yuma-pay-logs'
.\05_Monitoreo\iniciar_auditoria_lab.ps1 -BaseBoveda $base -DirectorioLogsWazuh $logs
.\tests\probar_recuperacion_auditoria.ps1 -BaseBoveda $base
```

El monitor consulta PostgreSQL cada 10 segundos. El publicador procesa una
pasada y espera 30 segundos antes de la siguiente. Ambos contenedores usan
la política de reinicio `unless-stopped`. La prueba detiene el publicador,
ejecuta dos veces la misma cancelación simulada y lo vuelve a iniciar.
Comprueba el saldo restituido, un solo evento y ambas entregas confirmadas.

Con el ID impreso, consulta la regla `100511` en Wazuh y revisa el objeto
`eventos/yuma-pay/cancelaciones/<id>.json` en S3. La prueba conserva la
cuenta simulada y el evento para inspección. Las credenciales quedan
fuera de Git. Quien administre Docker puede acceder a la configuración
local de los contenedores.
