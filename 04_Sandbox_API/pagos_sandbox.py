"""Autorizacion de pagos del catalogo sintetico de Yuma Pay."""

import json
from secrets import compare_digest


class PagosSandbox:
    def __init__(self, conectar, cuenta, token, catalogo):
        self._conectar = conectar
        self._cuenta = cuenta
        self._token = token.encode("utf-8")
        self._catalogo = catalogo

    def atender(self, manejador):
        import psycopg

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
        try:
            with self._conectar() as conexion:
                (registrada,) = conexion.execute(
                    "SELECT operacion.autorizar_pago(%s, %s, %s, %s)",
                    (self._cuenta, identificador, monto, decision),
                ).fetchone()
        except psycopg.Error as error:
            if error.sqlstate in {"P2001", "P0001"}:
                return manejador._json(409, {"error": "no se pudo reservar el pago"})
            if error.sqlstate == "P2002":
                return manejador._json(404, {"error": "cuenta de pagos no disponible"})
            return manejador._json(503, {"error": "autorizacion temporalmente no disponible"})

        return manejador._json(200, {
            "id_transaccion": identificador,
            "monto_cop": monto,
            "decision": registrada,
        })


def configurar_pagos(ruta_csv, cuenta, token, dsn):
    import pandas as pd
    import psycopg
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

    def conectar():
        return psycopg.connect(dsn, connect_timeout=3, options="-c statement_timeout=2000")

    with conectar() as conexion:
        (permitido,) = conexion.execute(
            """
            SELECT has_schema_privilege('operacion', 'USAGE')
               AND has_function_privilege(
                   'operacion.autorizar_pago(text,text,bigint,text)', 'EXECUTE'
               )
            """
        ).fetchone()
        if not permitido:
            raise ValueError("El usuario de PostgreSQL no tiene permisos de pagos.")

    return PagosSandbox(conectar, cuenta, token, catalogo)
