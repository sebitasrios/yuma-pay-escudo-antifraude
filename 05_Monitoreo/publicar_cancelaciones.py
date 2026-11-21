"""Entrega de eventos de cancelacion con confirmacion por destino."""

from datetime import timezone


COLUMNAS_ENTREGA = {
    "wazuh": "wazuh_entregado_en",
    "s3": "s3_entregado_en",
}


def publicar_uno(conectar, destino, entregar):
    """Entrega el siguiente evento pendiente y confirma su envio."""
    columna = COLUMNAS_ENTREGA[destino]

    with conectar() as conexion:
        fila = conexion.execute(
            f"""
            SELECT id_evento, monto_cop, ocurrido_en
            FROM operacion.eventos_cancelacion
            WHERE {columna} IS NULL
            ORDER BY ocurrido_en, id_evento
            LIMIT 1
            FOR UPDATE SKIP LOCKED
            """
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

        entregar(evento)
        conexion.execute(
            f"""
            UPDATE operacion.eventos_cancelacion
            SET {columna} = CURRENT_TIMESTAMP
            WHERE id_evento = %s
            """,
            (id_evento,),
        )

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

    clave = f"eventos/yuma-pay/cancelaciones/{evento['correlacion_id']}.json"
    cliente.put_object(
        Bucket=bucket,
        Key=clave,
        Body=json.dumps(evento, ensure_ascii=True, separators=(",", ":")).encode("utf-8"),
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
    args = parser.parse_args(argv)

    if not args.registro_wazuh and not args.bucket_s3:
        parser.error("Indica --registro-wazuh, --bucket-s3 o ambos.")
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

    return int(hubo_fallo)


if __name__ == "__main__":
    raise SystemExit(main())
