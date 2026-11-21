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
