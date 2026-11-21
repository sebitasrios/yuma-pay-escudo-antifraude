import json
import os
import re
import sys
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "04_Sandbox_API"))


@unittest.skipUnless(os.environ.get("YUMA_BOVEDA_TEST_DB"), "Requiere PostgreSQL de pruebas")
class CancelacionHTTPTest(unittest.TestCase):
    def test_cancelacion_autorizada(self):
        import psycopg
        import mock_api
        from autorizacion_cancelacion import AutorizacionRecuperacion

        base = os.environ["YUMA_BOVEDA_TEST_DB"]
        self.assertIsNotNone(re.fullmatch(r"yuma_pay_boveda_[0-9]+", base))
        cuenta = "prueba_http_" + uuid4().hex
        operacion = "op-prueba"

        def conectar():
            return psycopg.connect(
                host="127.0.0.1",
                dbname=base,
                user="yuma_admin",
                password=os.environ["YUMA_POSTGRES_PASSWORD"],
                connect_timeout=5,
            )

        def montos_eventos():
            with conectar() as db:
                filas = db.execute(
                    "SELECT monto_cop FROM operacion.eventos_cancelacion "
                    "WHERE id_cuenta = %s AND id_operacion = %s",
                    (cuenta, operacion),
                ).fetchall()
                return [monto for (monto,) in filas]

        def limpiar():
            with conectar() as db:
                db.execute("DELETE FROM operacion.eventos_cancelacion WHERE id_cuenta = %s", (cuenta,))
                db.execute("DELETE FROM operacion.reservas WHERE id_cuenta = %s", (cuenta,))
                db.execute("DELETE FROM operacion.cuentas WHERE id_cuenta = %s", (cuenta,))

        def estado():
            with conectar() as db:
                return db.execute(
                    """SELECT c.saldo_disponible_cop, r.estado, c.en_recuperacion
                       FROM operacion.cuentas c JOIN operacion.reservas r USING (id_cuenta)
                       WHERE c.id_cuenta = %s AND r.id_operacion = %s""",
                    (cuenta, operacion),
                ).fetchone()

        with conectar() as db:
            db.execute(
                "INSERT INTO operacion.cuentas (id_cuenta, saldo_disponible_cop) VALUES (%s, %s)",
                (cuenta, 500_000),
            )
            db.execute("SELECT operacion.reservar_fondos(%s, %s, %s)", (cuenta, operacion, 200_000))
            db.execute(
                "UPDATE operacion.cuentas SET en_recuperacion = true WHERE id_cuenta = %s",
                (cuenta,),
            )
        self.addCleanup(limpiar)

        class ManejadorPrueba(mock_api.Manejador):
            permisos_cancelacion = {}

        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            with psycopg.connect(
                host="127.0.0.1",
                dbname=base,
                user="yuma_boveda_api",
                password=os.environ["YUMA_BOVEDA_API_PASSWORD"],
                connect_timeout=5,
            ) as db_api:
                db_api.execute(
                    "UPDATE operacion.cuentas SET saldo_disponible_cop = 0 WHERE id_cuenta = %s",
                    (cuenta,),
                )
        self.assertEqual(estado(), (300_000, "activa", True))

        ManejadorPrueba.configurar_boveda_postgres(base, cuenta)
        emitir = ManejadorPrueba.emitir_permiso_cancelacion
        permiso = AutorizacionRecuperacion(cuenta, operacion)
        ahora = datetime.now(timezone.utc)
        vigencia = timedelta(minutes=5)
        self.assertEqual(ManejadorPrueba.vigencia_permiso_cancelacion, vigencia)

        with patch.object(mock_api, "datetime") as reloj:
            reloj.now.return_value = ahora - vigencia
            vencido = emitir(permiso)
            reloj.now.return_value = ahora
            registros = dict(ManejadorPrueba.permisos_cancelacion)
            with self.assertRaises(PermissionError):
                ManejadorPrueba.aprobar_cancelacion("otra-cuenta", operacion)
            with self.assertRaises(PermissionError):
                ManejadorPrueba.aprobar_cancelacion(cuenta, "otra-reserva")

            with conectar() as db:
                db.execute(
                    "UPDATE operacion.cuentas SET en_recuperacion = false WHERE id_cuenta = %s",
                    (cuenta,),
                )

            with self.assertRaises(PermissionError):
                ManejadorPrueba.aprobar_cancelacion(cuenta, operacion)
            self.assertEqual(estado(), (300_000, "activa", False))
            self.assertEqual(ManejadorPrueba.permisos_cancelacion, registros)

            with conectar() as db:
                db.execute(
                    "UPDATE operacion.cuentas SET en_recuperacion = true WHERE id_cuenta = %s",
                    (cuenta,),
                )

            valido = ManejadorPrueba.aprobar_cancelacion(cuenta, operacion)
            ajeno = emitir(AutorizacionRecuperacion("otra-cuenta", operacion))
            otra_reserva = emitir(AutorizacionRecuperacion(cuenta, "otra-reserva"))

            with ThreadingHTTPServer(("127.0.0.1", 0), ManejadorPrueba) as servidor:
                hilo = Thread(target=servidor.serve_forever, daemon=True)
                hilo.start()

                def solicitar(token):
                    headers = {"Authorization": f"Bearer {token}"} if token else {}
                    ruta = f"/v1/clientes/{cuenta}/reservas/{operacion}/cancelar"
                    with closing(HTTPConnection("127.0.0.1", servidor.server_port, timeout=5)) as http:
                        http.request("POST", ruta, headers=headers)
                        respuesta = http.getresponse()
                        return respuesta.status, json.loads(respuesta.read())

                try:
                    for caso, token, codigo in (
                        ("sin credencial", None, 401),
                        ("token vencido", vencido, 401),
                        ("otra cuenta", ajeno, 403),
                        ("otra reserva", otra_reserva, 403),
                    ):
                        with self.subTest(caso=caso):
                            self.assertEqual(solicitar(token)[0], codigo)
                            self.assertEqual(estado(), (300_000, "activa", True))

                    with conectar() as db:
                        db.execute(
                            "UPDATE operacion.cuentas SET en_recuperacion = false WHERE id_cuenta = %s",
                            (cuenta,),
                        )
                    self.assertEqual(solicitar(valido)[0], 403)
                    self.assertEqual(estado(), (300_000, "activa", False))

                    with conectar() as db:
                        db.execute(
                            "UPDATE operacion.cuentas SET en_recuperacion = true WHERE id_cuenta = %s",
                            (cuenta,),
                        )

                    self.assertEqual(montos_eventos(), [])
                    for intento in (1, 2):
                        with self.subTest(intento=intento):
                            self.assertEqual(solicitar(valido), (200, {"importe_liberado_cop": 200_000}))
                            self.assertEqual(estado(), (500_000, "cancelada", True))

                    self.assertEqual(montos_eventos(), [200_000])
                    reloj.now.return_value = ahora + vigencia
                    self.assertEqual(solicitar(valido)[0], 401)
                    self.assertEqual(estado(), (500_000, "cancelada", True))
                finally:
                    servidor.shutdown()
                    hilo.join()


if __name__ == "__main__":
    unittest.main(verbosity=2)
