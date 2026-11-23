import sys
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "03_Datos"))

from linea_base import SALIDAS, agregar_variables
from senales_en_linea import SenalesEnLinea


def comprobar_rechazo(calcular):
    try:
        calcular()
    except ValueError:
        return
    raise AssertionError("Se esperaba ValueError.")


def probar_limites():
    motor = SenalesEnLinea()
    salida = next(iter(SALIDAS))

    def procesar(operacion, fecha, monto):
        return motor.calcular(operacion, "cliente-prueba", fecha, salida, monto)

    assert procesar("A", "2026-09-25 23:30:00", 100) == (1, 100)
    assert procesar("B", "2026-09-26 00:30:00", 200) == (1, 200)
    assert procesar("C", "2026-09-26 00:30:00", 300) == (2, 500)
    assert procesar("B", "2026-09-26 00:30:00", 200) == (1, 200)
    comprobar_rechazo(lambda: procesar("B", "2026-09-26 00:30:00", 999))
    comprobar_rechazo(lambda: procesar("D", "2026-09-26 00:29:59", 999))
    assert procesar("E", "2026-09-26 00:30:01", 400) == (3, 900)


def probar_historico():
    historico = agregar_variables(pd.read_csv(RAIZ / "03_Datos/transacciones.csv"))
    motor = SenalesEnLinea()
    for fila in historico.itertuples(index=False):
        obtenido = motor.calcular(
            fila.id_transaccion, fila.id_cliente, fila.fecha_hora.isoformat(),
            fila.tipo_operacion, int(fila.monto_cop),
        )
        esperado = (int(fila.n_salidas_60min), int(fila.acumulado_dia_cop))
        assert obtenido == esperado, (fila.id_transaccion, obtenido, esperado)
    print(f"OK: ambas senales coinciden en {len(historico)} transacciones")


if __name__ == "__main__":
    probar_limites()
    print("OK: limites, cambio de dia, empates y reintentos")
    probar_historico()
