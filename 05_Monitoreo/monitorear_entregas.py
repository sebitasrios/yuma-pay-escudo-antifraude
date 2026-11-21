"""Consulta el estado de las entregas directamente en PostgreSQL."""

import argparse
import time

from publicar_cancelaciones import main as publicar


def monitorear(duracion):
    fin = time.monotonic() + duracion if duracion is not None else None
    while True:
        inicio = time.monotonic()
        codigo = publicar(["--verificar-estado"])
        print(f"monitor: codigo={codigo}", flush=True)

        siguiente = inicio + 10
        if fin is not None and siguiente >= fin:
            return codigo
        time.sleep(max(0, siguiente - time.monotonic()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duracion", type=int, help="Duracion de prueba en segundos.")
    args = parser.parse_args()
    if args.duracion is not None and args.duracion < 1:
        parser.error("--duracion debe ser mayor que cero.")
    raise SystemExit(monitorear(args.duracion))
