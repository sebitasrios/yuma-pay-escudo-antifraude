import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4


def main():
    base = sys.argv[1]
    carpeta = Path(__file__).resolve().parent
    archivo_env = Path(os.environ["LOCALAPPDATA"]) / "YumaPay" / "postgres" / "postgres.env"
    comando = [
        "docker", "compose", "-p", "yuma-pay-postgres",
        "--env-file", str(archivo_env), "-f", str(carpeta / "compose.yml"),
        "exec", "-T", "postgres", "psql", "-X", "-Atq",
        "-v", "ON_ERROR_STOP=1", "-U", "yuma_admin", "-d", base,
    ]

    def consultar(sql):
        return subprocess.run(
            [*comando, "-c", sql], capture_output=True, text=True, timeout=30
        )

    def ejecutar(sql):
        respuesta = consultar(sql)
        if respuesta.returncode != 0:
            raise RuntimeError(respuesta.stderr)
        return respuesta.stdout.strip()

    def comprobar(obtenido, esperado):
        if obtenido != esperado:
            raise AssertionError(f"Esperado {esperado!r}; obtenido {obtenido!r}")

    def crear_cuenta():
        cuenta = uuid4().hex
        ejecutar(
            "INSERT INTO operacion.cuentas (id_cuenta, saldo_disponible_cop) "
            f"VALUES ('{cuenta}', 500000)"
        )
        return cuenta

    def reserva_sql(cuenta, operacion, monto):
        return f"SELECT operacion.reservar_fondos('{cuenta}', '{operacion}', {monto})"

    def comprobar_saldo(cuenta, esperado):
        resultado = ejecutar(
            "SELECT c.saldo_disponible_cop, "
            "COALESCE(SUM(r.monto_cop) FILTER (WHERE r.estado = 'activa'), 0), "
            "c.en_recuperacion "
            "FROM operacion.cuentas c "
            "LEFT JOIN operacion.reservas r ON r.id_cuenta = c.id_cuenta "
            f"WHERE c.id_cuenta = '{cuenta}' GROUP BY c.id_cuenta"
        )
        comprobar(resultado, esperado)

    cuenta = crear_cuenta()
    solicitud = reserva_sql(cuenta, "op-001", 200_000)
    comprobar(ejecutar(solicitud), "200000")
    comprobar(ejecutar(solicitud), "200000")
    comprobar_saldo(cuenta, "300000|200000|f")
    print("OK: el reintento no duplica la reserva")

    ejecutar(f"UPDATE operacion.cuentas SET en_recuperacion = true WHERE id_cuenta = '{cuenta}'")
    comprobar_saldo(cuenta, "300000|200000|t")
    rechazo = consultar(reserva_sql(cuenta, "op-002", 100_000))
    if rechazo.returncode == 0 or "La cuenta esta en recuperacion." not in rechazo.stderr:
        raise AssertionError(f"Se esperaba el bloqueo de recuperacion: {rechazo.stderr}")
    comprobar_saldo(cuenta, "300000|200000|t")
    print("OK: una nueva conexion conserva la reserva y el bloqueo de recuperacion")
    inicio_cancelacion = Barrier(2, timeout=5)

    def cancelar():
        inicio_cancelacion.wait()
        return ejecutar(
            f"SELECT operacion.cancelar_reserva('{cuenta}', 'op-001')"
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        solicitudes = [pool.submit(cancelar) for _ in range(2)]
        comprobar([solicitud.result() for solicitud in solicitudes], ["200000", "200000"])

    comprobar_saldo(cuenta, "500000|0|t")
    comprobar(
        ejecutar(
            "SELECT estado FROM operacion.reservas "
            f"WHERE id_cuenta = '{cuenta}' AND id_operacion = 'op-001'"
        ),
        "cancelada",
    )

    rechazo = consultar(reserva_sql(cuenta, "op-nueva", 100_000))
    if rechazo.returncode == 0 or "La cuenta esta en recuperacion." not in rechazo.stderr:
        raise AssertionError(f"Se esperaba el bloqueo de recuperacion: {rechazo.stderr}")
    comprobar_saldo(cuenta, "500000|0|t")
    print("OK: cancelacion concurrente devuelve el saldo una sola vez y mantiene el bloqueo")

    cuenta_concurrente = crear_cuenta()
    inicio = Barrier(2, timeout=5)

    def intentar(operacion):
        inicio.wait()
        return consultar(reserva_sql(cuenta_concurrente, operacion, 300_000))

    with ThreadPoolExecutor(max_workers=2) as pool:
        resultados = list(pool.map(intentar, ("op-003", "op-004")))

    exitos = [r for r in resultados if r.returncode == 0]
    rechazos = [r for r in resultados if r.returncode != 0]
    comprobar(len(exitos), 1)
    comprobar(len(rechazos), 1)
    comprobar(exitos[0].stdout.strip(), "300000")
    if "Saldo disponible insuficiente." not in rechazos[0].stderr:
        raise AssertionError(rechazos[0].stderr)
    comprobar_saldo(cuenta_concurrente, "200000|300000|f")
    print("OK: dos conexiones compiten y solo una reserva fondos")
    print("Pruebas PostgreSQL de la boveda OK")


if __name__ == "__main__":
    main()
