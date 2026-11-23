"""Mide el sandbox HTTP con inferencia sobre senales historicas preparadas."""

import json
import math
import os
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from http.client import HTTPConnection, HTTPException
from urllib.parse import urlsplit


RAIZ = Path(__file__).resolve().parents[1]
TASA = 150
DURACION = 30


def solicitar(base, ruta):
    conexion = HTTPConnection(base.hostname, base.port, timeout=3)
    try:
        conexion.request("GET", ruta)
        respuesta = conexion.getresponse()
        if respuesta.status != 200:
            raise OSError(f"HTTP {respuesta.status}")
        return json.loads(respuesta.read())
    finally:
        conexion.close()


def medir(base, programada):
    inicio = time.perf_counter()
    try:
        lote = solicitar(base, "/v1/transacciones/siguiente?cantidad=1")
        (tx,) = lote["transacciones"]
        observacion = tx["observacion_riesgo"]
        if "es_fraude" in tx or "modalidad_fraude" in tx:
            raise ValueError("La API expuso una etiqueta de evaluacion.")
        revisar = observacion["recomendar_revision"]
        motivo = observacion["motivo"]
        if (
            observacion["modelo"] != "yuma-hgb-v1"
            or not 0 <= observacion["puntaje"] <= 1
            or type(revisar) is not bool
            or motivo != ("puntaje_sobre_umbral_sin_alerta_de_reglas" if revisar else None)
        ):
            raise ValueError("Observacion invalida.")
    except (OSError, HTTPException, ValueError, KeyError, TypeError) as error:
        return {"error": type(error).__name__}

    fin = time.perf_counter()
    return {
        "http_ms": 1000 * (fin - inicio),
        "desde_programacion_ms": 1000 * (fin - programada),
        "revision": revisar,
    }


def percentil(valores, proporcion):
    ordenados = sorted(valores)
    return round(ordenados[math.ceil(proporcion * len(ordenados)) - 1], 2)


def ejecutar(base):
    # Descarta el tramo de entrenamiento y el primer lote con observaciones.
    while True:
        lote = solicitar(base, "/v1/transacciones/siguiente?cantidad=500")
        if any("observacion_riesgo" in tx for tx in lote["transacciones"]):
            break
        if not lote["restantes"]:
            raise RuntimeError("La API no devolvio observaciones de riesgo.")

    cantidad = TASA * DURACION
    if lote["restantes"] < cantidad:
        raise RuntimeError("El tramo de prueba no tiene suficientes transacciones.")

    with ThreadPoolExecutor(max_workers=64) as pool:
        inicio = time.perf_counter()
        tareas = []
        for indice in range(cantidad):
            programada = inicio + indice / TASA
            time.sleep(max(0, programada - time.perf_counter()))
            tareas.append(pool.submit(medir, base, programada))
        resultados = [tarea.result() for tarea in tareas]
        transcurrido = time.perf_counter() - inicio

    correctas = [fila for fila in resultados if "error" not in fila]
    errores = {}
    for fila in resultados:
        if "error" in fila:
            nombre = fila["error"]
            errores[nombre] = errores.get(nombre, 0) + 1

    reporte = {
        "solicitudes_programadas_por_segundo": TASA,
        "solicitudes": cantidad,
        "correctas": len(correctas),
        "errores": errores,
        "tasa_error_pct": round(100 * (cantidad - len(correctas)) / cantidad, 2),
        "respuestas_correctas_por_segundo": round(len(correctas) / transcurrido, 2),
        "recomendaciones_de_revision": sum(fila["revision"] for fila in correctas),
    }
    for campo in ("http_ms", "desde_programacion_ms"):
        valores = [fila[campo] for fila in correctas]
        reporte[campo] = {
            "p95": percentil(valores, 0.95) if valores else None,
            "p99": percentil(valores, 0.99) if valores else None,
            "menor_300_ms": sum(valor < 300 for valor in valores),
        }
    print(json.dumps(reporte, indent=2))
    return 1 if errores else 0


def main():
    with socket.socket() as reserva:
        reserva.bind(("127.0.0.1", 0))
        puerto = reserva.getsockname()[1]

    base = urlsplit(f"http://127.0.0.1:{puerto}")
    entorno = dict(os.environ, OMP_NUM_THREADS="1")
    servidor = subprocess.Popen([
        sys.executable, "-B", "-u", str(RAIZ / "04_Sandbox_API/mock_api.py"),
        "--puerto", str(puerto), "--observar-riesgo",
    ], cwd=RAIZ, env=entorno)
    try:
        limite = time.monotonic() + 120
        while time.monotonic() < limite:
            if servidor.poll() is not None:
                raise RuntimeError("El sandbox termino antes de arrancar.")
            try:
                solicitar(base, "/v1/salud")
            except (OSError, HTTPException):
                time.sleep(0.2)
            else:
                return ejecutar(base)
        raise RuntimeError("El sandbox no estuvo listo en 120 segundos.")
    finally:
        servidor.terminate()
        try:
            servidor.wait(timeout=5)
        except subprocess.TimeoutExpired:
            servidor.kill()
            servidor.wait()


if __name__ == "__main__":
    raise SystemExit(main())
