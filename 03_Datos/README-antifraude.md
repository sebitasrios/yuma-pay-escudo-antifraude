# Evaluación del candidato antifraude

El sandbox ejecuta el candidato en modo observación con `--observar-riesgo`.
`observacion_riesgo` incluye la versión del modelo, el puntaje, la
recomendación de revisión y su motivo. El flujo de bloqueo sigue usando
las decisiones vigentes.

## Reproducir desde la raíz del repositorio

En un entorno virtual de Python:

```powershell
python -m pip install 'pandas>=2.2,<3' 'scikit-learn==1.8.0'
python -B 03_Datos/evaluar_candidato_yuma.py
python -B tests/probar_carga_antifraude.py
python -B -m unittest discover -s tests -p test_vault_recovery_flow.py -v
```

## Resultado histórico

Sobre las mismas 25.694 transacciones simuladas del tramo de prueba
hubo 301 fraudes. Las reglas señalaron 170 fraudes y 1.908 operaciones
legítimas. Las reglas más la recomendación del candidato señalaron
214 fraudes y 1.909 operaciones legítimas. La detección para revisión
pasó del 56,48 % al 71,10 %.

## Resultado HTTP en el laboratorio

Se programaron 150 solicitudes por segundo durante 30 segundos, una
transacción por solicitud. Las 4.500 respuestas fueron correctas, con
0 errores y 149,9 respuestas correctas por segundo. El p95 HTTP fue
41,37 ms y el p99, 48,71 ms. El p99 desde la programación fue 49,55 ms.
Las 4.500 solicitudes quedaron por debajo de 300 ms.

La medición incluye inferencia y respuesta HTTP con señales históricas
preparadas. Para validar el flujo completo falta medir el cálculo de
señales en tiempo real y la autorización del pago.

## Senales en linea en el sandbox

En modo observacion, la API calcula `n_salidas_60min` y
`acumulado_dia_cop` al entregar cada operacion de la reproduccion.
La ventana excluye el limite exacto de 60 minutos e incluye la
operacion actual cuando es una salida. El acumulado usa el dia
calendario del CSV. Las operaciones que no son salidas devuelven
cero en ambos campos.

La prueba `python -B tests/probar_senales_en_linea.py` verifico la
paridad en las 120.972 transacciones y cubrio reintentos, operaciones
fuera de orden, empates de hora y cambio de dia. La optimizacion
conservo puntajes y recomendaciones en 25.694 transacciones.

La carga con las dos senales activas completo 4.500 solicitudes,
con cero errores y 149,96 respuestas correctas por segundo. El p99
HTTP fue 187,25 ms y el p99 desde la programacion fue 187,82 ms.
Las 4.500 solicitudes quedaron por debajo de 300 ms.

El estado de estas dos senales vive en el proceso del sandbox.
Las demas senales siguen preparadas a partir del historico.

## Senales persistentes en PostgreSQL

En una base de demostracion, aplica
[la migracion de senales](../06_Infraestructura/postgres/senales-antifraude.sql)
y configura un usuario miembro de `yuma_senales_api`. El usuario puede
ejecutar la funcion de registro y carece de acceso directo a la tabla.
Configura `YUMA_SENALES_DSN` en el entorno donde ejecutas el sandbox.
Mant?n las credenciales fuera del repositorio.

```powershell
python -m pip install 'psycopg[binary,pool]>=3.2,<4'
python -B 04_Sandbox_API/mock_api.py --observar-riesgo --senales-postgres
```

El modo en memoria sigue siendo el predeterminado. En modo PostgreSQL,
cada reinicio del replay abre un flujo nuevo y conserva el anterior.
El servidor agrupa solicitudes compatibles y responde despu?s de
confirmar la transacci?n. Un fallo en el lote revierte sus escrituras.

En la prueba de Docker se programaron 4.500 solicitudes a 150 por segundo.
PostgreSQL con pool y agrupamiento complet? las 4.500 sin errores, con
149,57 respuestas correctas por segundo y p99 de 131,91 ms desde la
programaci?n. Una prueba de 24 solicitudes concurrentes verific? la
paridad entre HTTP, memoria y PostgreSQL. Otra prueba verific? que el
fallo de la segunda operaci?n revierte el lote completo.
