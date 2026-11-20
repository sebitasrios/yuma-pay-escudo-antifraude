import json
import sys
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "04_Sandbox_API"))

from autorizacion_cancelacion import AutorizacionRecuperacion, cancelar_reserva_autorizada
from mock_api import Manejador
from reserva_fondos import ReservaFondos


class FlujoRecuperacionTest(unittest.TestCase):
    def test_cancelar_reserva_no_reactiva_la_cuenta(self):
        cuenta = ReservaFondos(500_000)
        cuenta.reservar("op-001", 200_000)
        cuentas = {"A": cuenta}

        def sesion(cliente):
            return {
                "id_cliente": cliente,
                "valida": True,
                "dispositivo_reconocido": True,
                "verificacion_adicional_valida": False,
            }

        class ManejadorPrueba(Manejador):
            estado = SimpleNamespace(eventos={"A": [], "B": []})
            sesiones_sandbox = {
                "prueba-a1": sesion("A"),
                "prueba-a2": sesion("A"),
                "prueba-b": sesion("B"),
            }

        with ThreadingHTTPServer(("127.0.0.1", 0), ManejadorPrueba) as servidor:
            hilo = Thread(target=servidor.serve_forever, daemon=True)
            hilo.start()

            def consultar(cliente, token, esperado):
                conexion = HTTPConnection("127.0.0.1", servidor.server_port, timeout=5)
                try:
                    conexion.request(
                        "GET",
                        f"/v1/clientes/{cliente}/eventos",
                        headers={"Authorization": f"Bearer {token}"},
                    )
                    respuesta = conexion.getresponse()
                    cuerpo = json.loads(respuesta.read())
                    self.assertEqual(respuesta.status, esperado)
                    if esperado == 401:
                        self.assertNotIn("eventos", cuerpo)
                        self.assertTrue(cuerpo.get("correlacion_id"))
                        self.assertEqual(respuesta.getheader("WWW-Authenticate"), "Bearer")
                    else:
                        self.assertEqual(cuerpo, {"id_cliente": cliente, "eventos": []})
                finally:
                    conexion.close()

            try:
                consultar("A", "prueba-a1", 200)
                consultar("A", "prueba-a2", 200)
                consultar("B", "prueba-b", 200)

                ManejadorPrueba.iniciar_recuperacion_cuenta(cuentas, "A")
                consultar("A", "prueba-a1", 401)
                consultar("A", "prueba-a2", 401)
                with self.assertRaises(PermissionError):
                    cuenta.reservar("op-002", 100_000)
                self.assertEqual(cuenta.saldos(), (300_000, 200_000))

                permiso = AutorizacionRecuperacion("A", "op-001")
                for _ in range(2):
                    importe = cancelar_reserva_autorizada(
                        cuentas=cuentas,
                        id_cuenta="A",
                        id_operacion="op-001",
                        autorizacion=permiso,
                    )
                    self.assertEqual(importe, 200_000)
                    self.assertEqual(cuenta.saldos(), (500_000, 0))

                consultar("A", "prueba-a1", 401)
                consultar("A", "prueba-a2", 401)
                consultar("B", "prueba-b", 200)
                with self.assertRaises(PermissionError):
                    cuenta.reservar("op-002", 100_000)
                self.assertEqual(cuenta.saldos(), (500_000, 0))
            finally:
                servidor.shutdown()
                hilo.join()
