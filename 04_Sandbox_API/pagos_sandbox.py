"""Autorizacion de pagos del catalogo sintetico de Yuma Pay."""

import atexit
import json
from concurrent.futures import Future
from queue import Empty, Full, Queue
from secrets import compare_digest
from threading import Thread
from time import monotonic

from integracion_pagos import IntegracionPagos


class AutorizacionesPorLote:
    def __init__(self, conectar):
        self._conectar = conectar
        self._cola = Queue(maxsize=256)
        self._hilo = Thread(target=self._procesar, name="lotes-pagos", daemon=True)
        self._hilo.start()

    def autorizar(self, parametros):
        futuro = Future()
        try:
            self._cola.put_nowait((parametros, futuro))
        except Full:
            return None, "no_disponible"
        return futuro.result()

    def cerrar(self):
        self._cola.put(None)
        self._hilo.join()

    def _procesar(self):
        while True:
            primera = self._cola.get()
            if primera is None:
                return

            lote = [primera]
            hasta = monotonic() + 0.012
            cerrar_despues = False
            while len(lote) < 32:
                disponible = hasta - monotonic()
                if disponible <= 0:
                    break
                try:
                    operacion = self._cola.get(timeout=disponible)
                except Empty:
                    break
                if operacion is None:
                    cerrar_despues = True
                    break
                lote.append(operacion)

            try:
                resultados = self._ejecutar(lote)
            except Exception as error:
                for _, futuro in lote:
                    futuro.set_exception(error)
            else:
                for (_, futuro), resultado in zip(lote, resultados, strict=True):
                    futuro.set_result(resultado)
            if cerrar_despues:
                return

    def _ejecutar(self, lote):
        import psycopg

        resultados = []
        try:
            with self._conectar() as conexion:
                with conexion.transaction():
                    for parametros, _ in lote:
                        resultado = conexion.execute(
                            """
                            SELECT decision, error_codigo
                            FROM operacion.resultado_autorizar_pago(%s, %s, %s, %s)
                            """,
                            parametros,
                        ).fetchone()
                        resultados.append(resultado)
        except psycopg.Error:
            return [(None, "no_disponible")] * len(lote)

        return resultados


class PagosSandbox:
    def __init__(self, conectar, cuenta, token, catalogo):
        self._integracion = IntegracionPagos()
        self._lotes = AutorizacionesPorLote(conectar)
        atexit.register(self._lotes.cerrar)
        self._cuenta = cuenta
        self._token = token.encode("utf-8")
        self._catalogo = catalogo

    def atender(self, manejador):
        scheme, _, token = manejador.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not compare_digest(
            token.encode("utf-8"), self._token
        ):
            return manejador._json(401, {"error": "credencial de pagos no valida"})

        try:
            largo = int(manejador.headers.get("Content-Length", "0"))
            if not 0 < largo <= 4096:
                raise ValueError()
            solicitud = json.loads(manejador.rfile.read(largo))
        except ValueError:
            return manejador._json(400, {"error": "cuerpo JSON invalido"})

        if not isinstance(solicitud, dict) or set(solicitud) != {"id_transaccion"}:
            return manejador._json(400, {"error": "envia solo id_transaccion"})

        identificador = solicitud["id_transaccion"]
        if not isinstance(identificador, str) or not identificador:
            return manejador._json(400, {"error": "id_transaccion invalido"})

        operacion = self._catalogo.get(identificador)
        if operacion is None:
            return manejador._json(404, {"error": "pago no disponible para esta cuenta"})

        monto, decision = operacion
        if self._integracion.habilitada:
            correlacion, decision, motivo = self._integracion.evaluar(
                self._cuenta, identificador, monto, decision
            )
        registrada, error = self._lotes.autorizar(
            (self._cuenta, identificador, monto, decision)
        )
        if error in {"P2001", "P0001"}:
            return manejador._json(409, {"error": "no se pudo reservar el pago"})
        if error == "P2002":
            return manejador._json(404, {"error": "cuenta de pagos no disponible"})
        if error:
            return manejador._json(503, {"error": "autorizacion temporalmente no disponible"})

        resultado = {
            "id_transaccion": identificador,
            "monto_cop": monto,
            "decision": registrada,
        }
        if self._integracion.habilitada:
            resultado["correlacion_id"] = correlacion
            self._integracion.publicar({
                "correlacion_id": correlacion,
                "decision": registrada,
                "decision_propuesta_en_este_intento": decision,
                "motivo_del_intento": motivo,
                "proveedor_configurado": self._integracion.proveedor or None,
            })
        return manejador._json(200, resultado)


def configurar_pagos(ruta_csv, cuenta, token, dsn):
    import pandas as pd
    from psycopg_pool import ConnectionPool
    from linea_base import agregar_variables, aplicar_reglas

    if len(token) < 32:
        raise ValueError("Configura un token de pagos de al menos 32 caracteres.")

    datos = pd.read_csv(ruta_csv, encoding="utf-8-sig")
    datos = datos.drop(columns=["es_fraude", "modalidad_fraude"], errors="ignore")
    operaciones = agregar_variables(datos)
    reglas = aplicar_reglas(operaciones).sum(axis=1)

    catalogo = {}
    for fila, activas in zip(operaciones.itertuples(index=False), reglas, strict=True):
        if fila.id_cliente != cuenta or not fila.es_salida or fila.monto_cop <= 0:
            continue
        decision = ("aprobar", "desafiar", "rechazar")[min(int(activas), 2)]
        catalogo[fila.id_transaccion] = (int(fila.monto_cop), decision)

    if not catalogo:
        raise ValueError("La cuenta no tiene salidas en el catalogo sintetico.")

    pool = ConnectionPool(
        conninfo=dsn,
        kwargs={"connect_timeout": 3, "options": "-c statement_timeout=2000"},
        min_size=1,
        max_size=1,
        timeout=3,
        open=False,
    )
    atexit.register(pool.close)
    pool.open(wait=True, timeout=5)
    conectar = pool.connection

    with conectar() as conexion:
        (permitido,) = conexion.execute(
            """
            SELECT has_schema_privilege('operacion', 'USAGE')
               AND has_function_privilege(
                   'operacion.resultado_autorizar_pago(text,text,bigint,text)', 'EXECUTE'
               )
            """
        ).fetchone()
        if not permitido:
            raise ValueError("El usuario de PostgreSQL no tiene permisos de pagos.")

    return PagosSandbox(conectar, cuenta, token, catalogo)
