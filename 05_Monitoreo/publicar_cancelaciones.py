"""Entrega de eventos de cancelacion con confirmacion por destino."""

from datetime import timezone


COLUMNAS_ENTREGA = {
    "wazuh": "wazuh_entregado_en",
    "s3": "s3_entregado_en",
}


def publicar_uno(conectar, destino, entregar):
    """Reserva una entrega, envia fuera de la transaccion y confirma."""
    from uuid import uuid4

    confirmado = COLUMNAS_ENTREGA[destino]
    reserva = f"{destino}_reserva"
    reserva_hasta = f"{destino}_reserva_hasta"
    intento = uuid4()

    with conectar() as conexion:
        fila = conexion.execute(
            f"""
            WITH pendiente AS (
                SELECT id_evento
                FROM operacion.eventos_cancelacion
                WHERE {confirmado} IS NULL
                  AND ({reserva_hasta} IS NULL OR {reserva_hasta} <= clock_timestamp())
                ORDER BY ocurrido_en, id_evento
                LIMIT 1
                FOR UPDATE SKIP LOCKED
            )
            UPDATE operacion.eventos_cancelacion AS evento
            SET {reserva} = %s,
                {reserva_hasta} = clock_timestamp() + INTERVAL '60 seconds'
            FROM pendiente
            WHERE evento.id_evento = pendiente.id_evento
            RETURNING evento.id_evento, evento.monto_cop, evento.ocurrido_en
            """,
            (intento,),
        ).fetchone()

    if fila is None:
        return False

    id_evento, monto_cop, ocurrido_en = fila
    evento = {
        "evento": "reserva_cancelada",
        "correlacion_id": str(id_evento),
        "monto_cop": monto_cop,
        "fecha_utc": ocurrido_en.astimezone(timezone.utc).isoformat(),
    }

    try:
        entregar(evento)
    except Exception:
        with conectar() as conexion:
            conexion.execute(
                f"""
                UPDATE operacion.eventos_cancelacion
                SET {reserva} = NULL, {reserva_hasta} = NULL
                WHERE id_evento = %s AND {reserva} = %s
                """,
                (id_evento, intento),
            )
        raise

    with conectar() as conexion:
        resultado = conexion.execute(
            f"""
            UPDATE operacion.eventos_cancelacion
            SET {confirmado} = clock_timestamp(),
                {reserva} = NULL, {reserva_hasta} = NULL
            WHERE id_evento = %s AND {reserva} = %s
            """,
            (id_evento, intento),
        )
        if resultado.rowcount != 1:
            raise RuntimeError("La entrega perdio su reserva antes de confirmar.")

    return True


def entregar_wazuh(ruta, evento):
    """Agrega una linea JSON al archivo que recoge Wazuh."""
    import json
    import os

    linea = json.dumps(evento, ensure_ascii=True, separators=(",", ":")) + "\n"
    with open(ruta, "ab", buffering=0) as registro:
        datos = linea.encode("utf-8")
        if registro.write(datos) != len(datos):
            raise OSError("Escritura incompleta del evento de auditoria.")
        os.fsync(registro.fileno())


def entregar_s3(cliente, bucket, evento):
    """Guarda el evento con una clave estable para los reintentos."""
    import json

    import os
    from pathlib import Path
    from tempfile import NamedTemporaryFile
    from uuid import UUID

    clave = f"eventos/yuma-pay/cancelaciones/{evento['correlacion_id']}.json"
    datos = json.dumps(evento, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    respaldo = os.environ.get("YUMA_RESPALDO_CANCELACIONES")
    if respaldo:
        identificador = UUID(evento["correlacion_id"])
        carpeta = Path(respaldo) / "cancelaciones"
        carpeta.mkdir(parents=True, exist_ok=True)
        destino = carpeta / f"{identificador}.json"
        if destino.exists():
            if destino.read_bytes() != datos:
                raise ValueError("La copia de auditoria existente tiene contenido distinto.")
        else:
            temporal = None
            try:
                with NamedTemporaryFile(dir=carpeta, delete=False) as archivo:
                    temporal = Path(archivo.name)
                    archivo.write(datos)
                    archivo.flush()
                    os.fsync(archivo.fileno())
                os.replace(temporal, destino)
            finally:
                if temporal is not None:
                    temporal.unlink(missing_ok=True)

    cliente.put_object(
        Bucket=bucket,
        Key=clave,
        Body=datos,
        ContentType="application/json",
    )


def main(argv=None):
    import argparse
    import sys
    from functools import partial
    from urllib.parse import urlsplit

    parser = argparse.ArgumentParser(
        description="Publica eventos de cancelacion pendientes en Wazuh o S3."
    )
    parser.add_argument("--registro-wazuh", help="Archivo JSONL que recoge Wazuh.")
    parser.add_argument("--bucket-s3", help="Bucket privado para la evidencia.")
    parser.add_argument("--endpoint-s3", help="URL HTTPS del emulador de S3.")
    parser.add_argument("--ca-s3", help="Certificado CA del endpoint de S3.")
    parser.add_argument("--limite", type=int, default=25, help="Maximo por destino.")
    parser.add_argument("--verificar-estado", action="store_true", help="Informa entregas pendientes y atrasadas.")
    args = parser.parse_args(argv)

    if not (args.registro_wazuh or args.bucket_s3 or args.verificar_estado):
        parser.error("Indica --registro-wazuh, --bucket-s3 o --verificar-estado.")
    if args.limite < 1:
        parser.error("--limite debe ser mayor que cero.")
    if args.bucket_s3:
        endpoint = urlsplit(args.endpoint_s3 or "")
        if endpoint.scheme != "https" or not endpoint.hostname:
            parser.error("S3 requiere un --endpoint-s3 HTTPS explicito.")

    import psycopg

    def conectar():
        return psycopg.connect("", connect_timeout=5)

    destinos = {}
    if args.registro_wazuh:
        destinos["wazuh"] = partial(entregar_wazuh, args.registro_wazuh)
    if args.bucket_s3:
        def enviar_s3(evento):
            entregar_s3(cliente_s3(), args.bucket_s3, evento)

        from functools import lru_cache

        @lru_cache(maxsize=1)
        def cliente_s3():
            import boto3
            from botocore.config import Config

            return boto3.client(
                "s3",
                endpoint_url=args.endpoint_s3,
                verify=args.ca_s3 or True,
                config=Config(
                    connect_timeout=5,
                    read_timeout=10,
                    retries={"total_max_attempts": 1},
                    s3={"addressing_style": "path"},
                ),
            )

        destinos["s3"] = enviar_s3

    hubo_fallo = False
    for destino, entregar in destinos.items():
        confirmados = 0
        try:
            while confirmados < args.limite and publicar_uno(conectar, destino, entregar):
                confirmados += 1
        except Exception as error:
            hubo_fallo = True
            print(
                f"{destino}: fallo de publicacion ({type(error).__name__})",
                file=sys.stderr,
            )
        print(f"{destino}: {confirmados} entregas confirmadas")

    hay_atrasos = False
    if args.verificar_estado:
        import json
        from pathlib import Path

        try:
            ruta_sql = (
                Path(__file__).resolve().parents[1]
                / "06_Infraestructura/postgres/estado-entregas-cancelacion.sql"
            )
            consulta = ruta_sql.read_text(encoding="ascii")
            with conectar() as conexion:
                conexion.execute("SET TRANSACTION READ ONLY")
                conexion.execute("SET LOCAL statement_timeout = '1s'")
                fila = conexion.execute(consulta).fetchone()

            claves = (
                "wazuh_pendientes",
                "wazuh_atrasados",
                "s3_pendientes",
                "s3_atrasados",
            )
            estado = dict(zip(claves, fila, strict=True))
            hay_atrasos = bool(estado["wazuh_atrasados"] or estado["s3_atrasados"])
            print(json.dumps({"evento": "estado_entregas_cancelacion", **estado}))
        except Exception as error:
            hubo_fallo = True
            print(
                f"estado: fallo de verificacion ({type(error).__name__})",
                file=sys.stderr,
            )

    if hubo_fallo:
        return 1
    return 2 if hay_atrasos else 0


if __name__ == "__main__":
    raise SystemExit(main())
