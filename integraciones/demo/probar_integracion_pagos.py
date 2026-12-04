import json
import os
import secrets
import sys
from http.server import ThreadingHTTPServer
from threading import Thread
from time import perf_counter
from types import SimpleNamespace
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg
from psycopg import sql

sys.path.insert(0, "/proyecto/04_Sandbox_API")
import mock_api
from pagos_sandbox import PagosSandbox
from integracion_pagos import IntegracionPagos

base = os.environ["YUMA_PRUEBA_DB"]
if base != "yuma_pagos_46b2324d0e50":
    raise SystemExit("Esta prueba requiere la base aislada de pagos.")

modo = os.environ.get("YUMA_PRUEBA_PROVEEDOR", "opa")
configuraciones = {
    "opa": ("opa", "http://host.docker.internal:18102/v1/data/yumapay/riesgo", ""),
    "puntaje": ("puntaje", "http://host.docker.internal:18100/v1/riesgo", "demo-yuma-local"),
    "categoria": ("categoria", "http://host.docker.internal:18104/v1/categoria", ""),
    "caido": ("opa", "http://127.0.0.1:1/v1/data/yumapay/riesgo", ""),
}
if modo not in configuraciones:
    raise SystemExit(f"Modo desconocido: {modo}")

proveedor, url, credencial = configuraciones[modo]
os.environ.update(
    YUMA_RIESGO_PROVEEDOR=proveedor,
    YUMA_RIESGO_URL=url,
    YUMA_RIESGO_TOKEN=credencial,
    YUMA_DECISION_WEBHOOK="http://host.docker.internal:18103/yuma/decisiones",
)

def post(url, datos, token=None):
    cabeceras = {"Content-Type": "application/json"}
    if token:
        cabeceras["Authorization"] = "Bearer " + token
    solicitud = Request(url, json.dumps(datos).encode(), cabeceras)
    with urlopen(solicitud, timeout=5) as respuesta:
        return json.load(respuesta)

# Comprueba el proveedor configurado antes de crear la cuenta.
with urlopen("http://host.docker.internal:18103/", timeout=5):
    pass
esperado = "proveedor_no_disponible" if modo == "caido" else "riesgo_externo_alto"
_, decision_sondeo, motivo_sondeo = IntegracionPagos().evaluar(
    "sondeo", uuid4().hex, 150000, "aprobar"
)
if (decision_sondeo, motivo_sondeo) != ("desafiar", esperado):
    raise RuntimeError(f"Sondeo inesperado: {decision_sondeo}, {motivo_sondeo}")

marca = uuid4().hex[:12]
cuenta = "C-INTEGRACION-" + marca
rol = "yuma_demo_" + marca
clave = secrets.token_urlsafe(32)
token = secrets.token_urlsafe(32)
opciones = dict(host="127.0.0.1", dbname=base, connect_timeout=5)

def conectar_pagos():
    return psycopg.connect(**opciones, user=rol, password=clave)

with psycopg.connect(
    **opciones, user="yuma_admin",
    password=os.environ["YUMA_POSTGRES_PASSWORD"], autocommit=True,
) as admin:
    admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
        sql.Identifier(rol), sql.Literal(clave)
    ))
    try:
        admin.execute(sql.SQL("GRANT yuma_pagos_api TO {}").format(sql.Identifier(rol)))
        admin.execute(
            "INSERT INTO operacion.cuentas (id_cuenta, saldo_disponible_cop) VALUES (%s, %s)",
            (cuenta, 500000),
        )

        def estado():
            saldo = admin.execute(
                "SELECT saldo_disponible_cop FROM operacion.cuentas WHERE id_cuenta = %s",
                (cuenta,),
            ).fetchone()[0]
            reservas = admin.execute(
                "SELECT count(*) FROM operacion.reservas WHERE id_cuenta = %s",
                (cuenta,),
            ).fetchone()[0]
            return saldo, reservas

        catalogo = {"riesgo-alto": (150000, "aprobar"), "riesgo-bajo": (19600, "aprobar")}

        class ManejadorPrueba(mock_api.Manejador):
            estado = SimpleNamespace(pagos=PagosSandbox(conectar_pagos, cuenta, token, catalogo))

        with ThreadingHTTPServer(("127.0.0.1", 0), ManejadorPrueba) as servidor:
            hilo = Thread(target=servidor.serve_forever, daemon=True)
            hilo.start()
            ruta = f"http://127.0.0.1:{servidor.server_port}/v1/pagos/autorizar"
            try:
                for caso, decision, saldo, reservas in (
                    ("riesgo-alto", "desafiar", 500000, 0),
                    ("riesgo-bajo", "desafiar" if modo == "caido" else "aprobar",
                     500000 if modo == "caido" else 480400, 0 if modo == "caido" else 1),
                ):
                    reloj = perf_counter()
                    resultado = post(ruta, {"id_transaccion": caso}, token)
                    latencia_ms = (perf_counter() - reloj) * 1000
                    assert resultado["decision"] == decision, resultado
                    assert estado() == (saldo, reservas), estado()
                    if caso == "riesgo-bajo":
                        assert post(ruta, {"id_transaccion": caso}, token) == resultado
                        assert estado() == (saldo, reservas), estado()
                    print(
                        f"OK: modo={modo} caso={caso} decision={decision} "
                        f"saldo={saldo} reservas={reservas} HTTP_ms={latencia_ms:.2f} "
                        f"ID={resultado['correlacion_id']}",
                        flush=True,
                    )
            finally:
                servidor.shutdown()
                hilo.join()
    finally:
        admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(rol)))
