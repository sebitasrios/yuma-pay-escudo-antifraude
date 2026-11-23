"""Ejecuta el publicador del laboratorio con TLS hasta AWS Emulator."""

import os
import select
import socket
import socketserver
import time
from threading import Thread

from publicar_cancelaciones import main as publicar


class PuenteS3(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.create_connection(("aws-emulator", 9297), timeout=5) as remoto:
            conexiones = (self.request, remoto)
            while True:
                listos, _, _ = select.select(conexiones, [], [], 20)
                if not listos:
                    return
                for origen in listos:
                    datos = origen.recv(65536)
                    if not datos:
                        return
                    destino = remoto if origen is self.request else self.request
                    destino.sendall(datos)


def main():
    os.environ.setdefault("YUMA_RESPALDO_CANCELACIONES", "/wazuh-logs/respaldo-s3")
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), PuenteS3) as puente:
        puente.daemon_threads = True
        hilo = Thread(target=puente.serve_forever, daemon=True)
        hilo.start()
        try:
            argumentos = [
                "--registro-wazuh", "/wazuh-logs/cancelaciones.jsonl",
                "--bucket-s3", "yuma-pay-auditoria-lab",
                "--endpoint-s3", f"https://127.0.0.1:{puente.server_address[1]}",
                "--ca-s3", "/certificados/ca.pem",
                "--limite", "25",
            ]
            while True:
                codigo = publicar(argumentos)
                print(f"publicador: codigo={codigo}", flush=True)
                time.sleep(30)
        finally:
            puente.shutdown()
            hilo.join()


if __name__ == "__main__":
    main()
