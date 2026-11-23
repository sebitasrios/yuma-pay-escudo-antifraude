#!/usr/bin/env python3
"""
Sandbox de Yuma Pay (organización ficticia): API simulada para el reto antifraude.

Entrega transacciones sin la etiqueta de fraude, recibe la decisión de tu sistema
y calcula los indicadores contra la etiqueta real.

Uso:
    python mock_api.py                      # puerto 8080, datos en ../03_Datos
    python mock_api.py --puerto 9000 --datos ruta/a/03_Datos

Solo usa la biblioteca estándar de Python 3.9 o superior.
"""
import argparse
import csv
import json
import logging
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, urlparse
from uuid import uuid4
from autorizacion_cancelacion import AutorizacionRecuperacion, cancelar_reserva_autorizada
from datetime import timedelta
from secrets import token_urlsafe
from cancelacion_postgres import CancelacionPostgres
from politica_acceso import evaluar_acceso

OCULTAS = {"es_fraude", "modalidad_fraude"}
ENTEROS = {"monto_cop", "saldo_antes_cop", "destino_nuevo", "dispositivo_nuevo", "cambio_clave_24h",
           "cambio_sim_48h", "ip_departamento_distinto", "antiguedad_cuenta_dias"}
DECISIONES = {"aprobar", "desafiar", "retener", "rechazar"}
BLOQUEAN = {"retener", "rechazar"}          # el dinero no sale
MAX_LOTE = 500


class Estado:
    def __init__(self, carpeta: Path):
        self.candado = Lock()
        self.transacciones, self.etiquetas, self.montos = [], {}, {}
        with open(carpeta / "transacciones.csv", encoding="utf-8-sig", newline="") as f:
            for fila in csv.DictReader(f):
                self.etiquetas[fila["id_transaccion"]] = int(fila["es_fraude"])
                self.montos[fila["id_transaccion"]] = int(fila["monto_cop"])
                self.transacciones.append({k: (int(v) if k in ENTEROS else v) for k, v in fila.items() if k not in OCULTAS})
        self.eventos = {}
        with open(carpeta / "eventos_app.csv", encoding="utf-8-sig", newline="") as f:
            for fila in csv.DictReader(f):
                self.eventos.setdefault(fila["id_cliente"], []).append(fila)
        self.reiniciar()

    def reiniciar(self):
        self.cursor, self.entregadas, self.decisiones = 0, {}, {}
        motor = getattr(self, "motor_senales", None)
        if motor is not None:
            crear_motor = getattr(self, "crear_motor_senales", type(motor))
            self.motor_senales = crear_motor()

    def calcular_senales_lote(self, lote):
        motor = getattr(self, "motor_senales", None)
        if motor is None:
            return lote
        operaciones = [
            (
                tx["id_transaccion"], tx["id_cliente"], tx["fecha_hora"],
                tx["tipo_operacion"], tx["monto_cop"],
            )
            for tx in lote
        ]
        if hasattr(motor, "calcular_lote"):
            senales = motor.calcular_lote(operaciones)
        else:
            senales = [motor.calcular(*operacion) for operacion in operaciones]
        return [
            {**tx, "n_salidas_60min": salidas, "acumulado_dia_cop": acumulado}
            for tx, (salidas, acumulado) in zip(lote, senales, strict=True)
        ]

    def siguiente(self, cantidad):
        with self.candado:
            lote = self.transacciones[self.cursor:self.cursor + cantidad]
            lote = self.calcular_senales_lote(lote)
            self.cursor += len(lote)
            ahora = time.perf_counter()
            for t in lote:
                self.entregadas[t["id_transaccion"]] = ahora
            return lote, len(self.transacciones) - self.cursor

    def decidir(self, d):
        idt = d["id_transaccion"]
        with self.candado:
            entregada = self.entregadas.get(idt)
            latencia = round(1000 * (time.perf_counter() - entregada), 1) if entregada else None
            self.decisiones[idt] = dict(decision=d["decision"], puntaje=d.get("puntaje"), latencia_ms=latencia)
            return latencia

    def metricas(self):
        with self.candado:
            vp = fp = fn = vn = desafios = 0
            monto_fraude = monto_protegido = monto_fraude_rechazado = 0
            latencias = []
            for idt, d in self.decisiones.items():
                fraude, bloquea = self.etiquetas[idt] == 1, d["decision"] in BLOQUEAN
                desafios += d["decision"] == "desafiar"
                if d["latencia_ms"] is not None:
                    latencias.append(d["latencia_ms"])
                if fraude:
                    monto_fraude += self.montos[idt]
                    if d["decision"] == "rechazar":
                        monto_fraude_rechazado += self.montos[idt]
                    if bloquea or d["decision"] == "desafiar":
                        vp += 1
                        monto_protegido += self.montos[idt]
                    else:
                        fn += 1
                elif bloquea:
                    fp += 1
                else:
                    vn += 1
            latencias.sort()
            pct = lambda a, b: round(100 * a / b, 2) if b else None  # noqa: E731
            return {
                "transacciones_decididas": len(self.decisiones),
                "transacciones_pendientes": len(self.transacciones) - len(self.decisiones),
                "fraudes_en_lo_decidido": vp + fn,
                "fraude_detectado_pct": pct(vp, vp + fn),
                "monto_fraude_protegido_pct": pct(monto_protegido, monto_fraude),
                "monto_fraude_rechazado_cop": monto_fraude_rechazado,
                "falsos_positivos_pct": pct(fp, vp + fp),
                "clientes_legitimos_bloqueados_pct": pct(fp, fp + vn),
                "desafios": desafios,
                "latencia_ms_p50": latencias[len(latencias) // 2] if latencias else None,
                "latencia_ms_p99": latencias[min(len(latencias) - 1, int(len(latencias) * 0.99))] if latencias else None,
                "nota": "Detectado = fraude con decisión desafiar, retener o rechazar. "
                        "Falso positivo = operación legítima retenida o rechazada. "
                        "La latencia se mide desde la entrega de la transacción hasta la decisión.",
            }


class ServidorSandbox(ThreadingHTTPServer):
    request_queue_size = 128


class Manejador(BaseHTTPRequestHandler):
    estado: Estado = None
    server_version = "YumaPaySandbox/1.0"
    sesiones_sandbox: dict[str, dict] = {}
    cuentas_cancelacion = {}
    permisos_cancelacion: dict[str, tuple[AutorizacionRecuperacion, datetime]] = {}

    vigencia_permiso_cancelacion = timedelta(minutes=5)

    @classmethod
    def iniciar_recuperacion_cuenta(cls, cuentas, id_cuenta: str) -> None:
        """Bloquea nuevas reservas y revoca las sesiones de la cuenta."""
        cuenta = cuentas[id_cuenta]
        cuenta.iniciar_recuperacion()

        for sesion in cls.sesiones_sandbox.values():
            if sesion["id_cliente"] == id_cuenta:
                sesion["valida"] = False


    def _json(self, codigo, cuerpo):
        datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(datos)))
        self.send_header("Access-Control-Allow-Origin", "*")
        if codigo == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        self.end_headers()
        self.wfile.write(datos)

    def _denegar_eventos(self, codigo, mensaje, motivo):
        correlacion_id = uuid4().hex
        evento = {
            "fecha_utc": datetime.now(timezone.utc).isoformat(),
            "evento": "acceso_eventos_denegado",
            "ruta": "/v1/clientes/{id_cliente}/eventos",
            "estado_http": codigo,
            "motivo": motivo,
            "correlacion_id": correlacion_id,
        }
        logging.getLogger("yuma_pay.auditoria").warning("%s", json.dumps(evento))
        return self._json(codigo, {"error": mensaje, "correlacion_id": correlacion_id})

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        partes = [p for p in url.path.split("/") if p]
        if partes == ["v1", "salud"]:
            return self._json(200, {"estado": "ok", "transacciones": len(self.estado.transacciones)})
        if partes == ["v1", "transacciones", "siguiente"]:
            try:
                cantidad = max(1, min(MAX_LOTE, int(q.get("cantidad", ["1"])[0])))
            except ValueError:
                return self._json(400, {"error": "cantidad debe ser un número entero"})
            try:
                leer = getattr(self.estado, "despachar_siguiente", self.estado.siguiente)
                lote, restantes = leer(cantidad)
            except OSError:
                return self._json(503, {"error": "senales temporalmente no disponibles"})
            observar = getattr(self.estado, "observar_riesgo", None)
            if observar is not None:
                lote = observar(lote)
            return self._json(200, {"transacciones": lote, "restantes": restantes})
        if len(partes) == 4 and partes[:2] == ["v1", "clientes"] and partes[3] == "eventos":
            esquema, _, token = self.headers.get("Authorization", "").partition(" ")
            token = token.strip()
            sesion = (
                self.sesiones_sandbox.get(token)
                if esquema.lower() == "bearer" and token
                else None
            )
            if sesion is None:
                return self._denegar_eventos(401, "sesion no valida", "sesion_ausente_o_invalida")
            if sesion["valida"] is not True:
                return self._denegar_eventos(401, "sesion no valida", "sesion_no_activa")

            acceso = evaluar_acceso(
                sesion_valida=sesion["valida"],
                tiene_permiso=sesion["id_cliente"] == partes[2],
                dispositivo_reconocido=sesion["dispositivo_reconocido"],
                verificacion_adicional_valida=sesion["verificacion_adicional_valida"],
            )
            if acceso != "permitir":
                motivo = (
                    "verificacion requerida"
                    if acceso == "exigir_verificacion"
                    else "acceso denegado"
                )
                motivo_auditoria = (
                    "dispositivo_pendiente_de_verificacion"
                    if acceso == "exigir_verificacion"
                    else "permiso_insuficiente"
                )
                return self._denegar_eventos(403, motivo, motivo_auditoria)

            eventos = self.estado.eventos.get(partes[2], [])
            hasta = q.get("hasta", [None])[0]
            if hasta:
                eventos = [e for e in eventos if e["fecha_hora"] <= hasta]
            return self._json(200, {"id_cliente": partes[2], "eventos": eventos})
        if partes == ["v1", "metricas"]:
            return self._json(200, self.estado.metricas())
        self._json(404, {"error": "ruta no encontrada"})

    @classmethod
    def configurar_boveda_postgres(cls, base: str, id_cuenta: str) -> None:
        import os

        import psycopg

        clave = os.environ.get("YUMA_BOVEDA_API_PASSWORD")
        if not clave:
            raise ValueError("Falta YUMA_BOVEDA_API_PASSWORD.")

        def conectar():
            return psycopg.connect(
                host="127.0.0.1",
                dbname=base,
                user="yuma_boveda_api",
                password=clave,
                connect_timeout=5,
            )

        with conectar() as conexion:
            existe = conexion.execute(
                "SELECT 1 FROM operacion.cuentas WHERE id_cuenta = %s",
                (id_cuenta,),
            ).fetchone()
        if existe is None:
            raise ValueError("La cuenta de laboratorio no existe en PostgreSQL.")

        cls.cuentas_cancelacion = {id_cuenta: CancelacionPostgres(id_cuenta, conectar)}

    @classmethod
    def emitir_permiso_cancelacion(cls, permiso: AutorizacionRecuperacion) -> str:
        """Emite un token para una autorizacion ya validada por el servidor."""
        token = token_urlsafe(32)
        vence = datetime.now(timezone.utc) + cls.vigencia_permiso_cancelacion
        cls.permisos_cancelacion[token] = (permiso, vence)
        return token

    @classmethod
    def aprobar_cancelacion(cls, id_cuenta: str, id_operacion: str) -> str:
        """Accion interna para un operador de recuperacion ya autorizado."""
        cuenta = cls.cuentas_cancelacion.get(id_cuenta)
        if cuenta is None or not cuenta.puede_aprobar_cancelacion(id_operacion):
            raise PermissionError("Cancelacion no aprobada.")
        return cls.emitir_permiso_cancelacion(
            AutorizacionRecuperacion(id_cuenta, id_operacion)
        )

    def _cancelar_reserva(self, id_cuenta, id_operacion):
        esquema, _, token = self.headers.get("Authorization", "").partition(" ")
        credencial = (
            self.permisos_cancelacion.get(token.strip())
            if esquema.lower() == "bearer" and token.strip()
            else None
        )
        if credencial is None:
            return self._json(401, {"error": "credencial de recuperacion no valida"})

        permiso, vence = credencial
        if datetime.now(timezone.utc) >= vence:
            return self._json(401, {"error": "credencial de recuperacion no valida"})

        try:
            importe = cancelar_reserva_autorizada(
                cuentas=self.cuentas_cancelacion,
                id_cuenta=id_cuenta,
                id_operacion=id_operacion,
                autorizacion=permiso,
            )
        except PermissionError:
            return self._json(403, {"error": "cancelacion no autorizada"})

        return self._json(200, {"importe_liberado_cop": importe})

    def do_POST(self):
        partes = [p for p in urlparse(self.path).path.split("/") if p]
        if partes == ["v1", "reiniciar"]:
            with self.estado.candado:
                self.estado.reiniciar()
            return self._json(200, {"reiniciado": True})
        if (
            len(partes) == 6
            and partes[:2] == ["v1", "clientes"]
            and partes[3] == "reservas"
            and partes[5] == "cancelar"
        ):
            return self._cancelar_reserva(partes[2], partes[4])
        if partes == ["v1", "pagos", "autorizar"]:
            pagos = getattr(self.estado, "pagos", None)
            if pagos is None:
                return self._json(404, {"error": "ruta no encontrada"})
            return pagos.atender(self)
        if partes != ["v1", "decisiones"]:
            return self._json(404, {"error": "ruta no encontrada"})
        try:
            largo = int(self.headers.get("Content-Length", "0"))
            cuerpo = json.loads(self.rfile.read(largo) or b"{}")
        except (ValueError, json.JSONDecodeError):
            return self._json(400, {"error": "el cuerpo debe ser JSON válido"})
        lista = cuerpo if isinstance(cuerpo, list) else [cuerpo]
        respuestas = []
        for d in lista:
            if not isinstance(d, dict) or d.get("id_transaccion") not in self.estado.etiquetas:
                return self._json(400, {"error": "id_transaccion desconocido o ausente"})
            if d.get("decision") not in DECISIONES:
                return self._json(400, {"error": f"decision debe ser una de {sorted(DECISIONES)}"})
            p = d.get("puntaje")
            if p is not None and not (isinstance(p, (int, float)) and 0 <= p <= 1):
                return self._json(400, {"error": "puntaje debe estar entre 0 y 1"})
        for d in lista:
            respuestas.append({"id_transaccion": d["id_transaccion"], "recibida": True, "latencia_ms": self.estado.decidir(d)})
        self._json(201, respuestas if isinstance(cuerpo, list) else respuestas[0])

    def log_message(self, *args):  # silencio en consola
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Sandbox de la API antifraude de Yuma Pay (ficticia)")
    ap.add_argument("--puerto", type=int, default=8080)
    ap.add_argument("--datos", type=Path, default=Path(__file__).resolve().parent.parent / "03_Datos")
    ap.add_argument("--boveda-base", help="Base PostgreSQL del laboratorio")
    ap.add_argument("--boveda-cuenta", help="Cuenta de laboratorio habilitada")
    ap.add_argument("--observar-riesgo", action="store_true")
    ap.add_argument("--senales-postgres", action="store_true",
                    help="Usa PostgreSQL para las senales del replay.")
    ap.add_argument("--pagos-cuenta", help="Cuenta sintetica habilitada para pagos")
    args = ap.parse_args()
    if args.senales_postgres and not args.observar_riesgo:
        ap.error("--senales-postgres requiere --observar-riesgo")
    if bool(args.boveda_base) != bool(args.boveda_cuenta):
        ap.error("--boveda-base y --boveda-cuenta deben usarse juntos")
    if args.boveda_base:
        try:
            Manejador.configurar_boveda_postgres(args.boveda_base, args.boveda_cuenta)
        except (ImportError, ValueError) as error:
            ap.error(str(error))
    Manejador.estado = Estado(args.datos)
    if args.pagos_cuenta:
        import os
        import sys

        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "03_Datos"))
        from pagos_sandbox import configurar_pagos

        token_pagos = os.environ.get("YUMA_PAGOS_TOKEN")
        dsn_pagos = os.environ.get("YUMA_PAGOS_DSN")
        if not token_pagos or not dsn_pagos:
            ap.error("--pagos-cuenta requiere YUMA_PAGOS_TOKEN y YUMA_PAGOS_DSN")
        try:
            import psycopg
        except ImportError:
            ap.error("--pagos-cuenta requiere psycopg")
        try:
            Manejador.estado.pagos = configurar_pagos(
                args.datos / "transacciones.csv", args.pagos_cuenta, token_pagos, dsn_pagos
            )
        except ImportError:
            ap.error("--pagos-cuenta requiere psycopg[binary,pool]")
        except ValueError as error:
            ap.error(str(error))
        except psycopg.Error:
            ap.error("No se pudo verificar PostgreSQL para pagos.")
    if args.observar_riesgo:
        import sys

        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "03_Datos"))
        from evaluar_candidato_yuma import preparar_evaluacion
        from senales_en_linea import SenalesEnLinea

        Manejador.estado.transacciones.sort(
            key=lambda tx: (tx["fecha_hora"], tx["id_transaccion"])
        )
        if args.senales_postgres:
            import atexit
            import os
            from uuid import uuid4

            try:
                import psycopg
                from psycopg_pool import ConnectionPool, PoolTimeout
            except ImportError:
                ap.error("--senales-postgres requiere psycopg y psycopg_pool")

            from lotes_senales import LotesSenales
            from senales_postgres import SenalesPostgres

            dsn = os.environ.get("YUMA_SENALES_DSN")
            if not dsn:
                ap.error("Falta YUMA_SENALES_DSN")

            pool = ConnectionPool(
                conninfo=dsn,
                kwargs={"connect_timeout": 3, "options": "-c statement_timeout=2000"},
                min_size=1,
                max_size=1,
                timeout=3,
                num_workers=1,
                open=False,
            )
            atexit.register(pool.close)
            conectar = pool.connection
            try:
                pool.open(wait=True, timeout=5)
                with conectar() as conexion:
                    uso_esquema, ejecutar = conexion.execute(
                        """
                        SELECT has_schema_privilege('antifraude', 'USAGE'),
                               has_function_privilege(
                                   'antifraude.registrar_operacion(uuid,text,text,timestamp,boolean,bigint)',
                                   'EXECUTE'
                               )
                        """
                    ).fetchone()
                    if not (uso_esquema and ejecutar):
                        ap.error("El usuario no tiene los permisos de senales.")
            except (psycopg.Error, PoolTimeout):
                ap.error("No se pudo verificar la conexion o funcion de senales.")

            def crear_motor_senales():
                return SenalesPostgres(conectar, uuid4())

            Manejador.estado.crear_motor_senales = crear_motor_senales
            despachador = LotesSenales(Manejador.estado.siguiente)
            atexit.register(despachador.cerrar)
            Manejador.estado.despachar_siguiente = despachador.siguiente
        else:
            Manejador.estado.crear_motor_senales = SenalesEnLinea

        Manejador.estado.motor_senales = Manejador.estado.crear_motor_senales()

        _, Manejador.estado.observar_riesgo = preparar_evaluacion(
            args.datos / "transacciones.csv"
        )
    print(f"Sandbox Yuma Pay en http://localhost:{args.puerto}/v1/salud  ({len(Manejador.estado.transacciones)} transacciones)")
    ServidorSandbox(("127.0.0.1", args.puerto), Manejador).serve_forever()
