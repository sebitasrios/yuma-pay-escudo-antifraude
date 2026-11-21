import argparse
import io
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd


RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "03_Datos"))

from linea_base import evaluar, imprimir_indicadores


def main():
    argumentos = argparse.ArgumentParser(description="Verifica la linea base desde PostgreSQL.")
    argumentos.add_argument("--base", default="yuma_pay")
    base = argumentos.parse_args().base

    archivo_env = Path(os.environ["LOCALAPPDATA"]) / "YumaPay" / "postgres" / "postgres.env"
    compose = Path(__file__).with_name("compose.yml")
    comando = [
        "docker", "compose", "-p", "yuma-pay-postgres",
        "--env-file", str(archivo_env), "-f", str(compose),
        "exec", "-T", "postgres", "psql",
        "-X", "-q", "-v", "ON_ERROR_STOP=1",
        "-U", "yuma_admin", "-d", base,
        "-c", "COPY evaluacion.transacciones TO STDOUT WITH (FORMAT csv, HEADER true)",
    ]
    salida = subprocess.check_output(comando)
    datos = pd.read_csv(io.BytesIO(salida), encoding="utf-8")

    for campo in (
        "destino_nuevo", "dispositivo_nuevo", "cambio_clave_24h",
        "cambio_sim_48h", "ip_departamento_distinto", "es_fraude",
    ):
        datos[campo] = datos[campo].map({"t": 1, "f": 0})

    transacciones, reglas = evaluar(datos)
    resultado = imprimir_indicadores(transacciones, reglas)

    esperados = {
        "transacciones": 120_972,
        "alertas": 9_687,
        "fraude_detectado_pct": 62.6,
        "falsos_positivos_pct": 89.0,
    }
    for indicador, esperado in esperados.items():
        obtenido = resultado[indicador]
        if obtenido != esperado:
            raise SystemExit(f"{indicador}: esperado {esperado}, obtenido {obtenido}")

    print("OK: PostgreSQL reproduce la linea base de Yuma Pay")


if __name__ == "__main__":
    main()
