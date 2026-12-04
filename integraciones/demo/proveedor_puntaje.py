import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import UUID


parser = argparse.ArgumentParser()
parser.add_argument("modo", choices=["proveedor", "adaptador"])
parser.add_argument("--token", required=True)
args = parser.parse_args()

es_proveedor = args.modo == "proveedor"
puerto = 18100 if es_proveedor else 18101
ruta = "/v1/riesgo" if es_proveedor else "/v1/integracion/evaluar"


class Servicio(BaseHTTPRequestHandler):
    def responder(self, codigo, datos):
        cuerpo = json.dumps(datos).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_POST(self):
        if self.path != ruta:
            return self.responder(404, {"error": "ruta_desconocida"})
        if self.headers.get("Authorization") != f"Bearer {args.token}":
            return self.responder(401, {"error": "credencial_invalida"})

        try:
            tamano = int(self.headers.get("Content-Length", "0"))
            if not 0 < tamano <= 4096:
                raise ValueError
            datos = json.loads(self.rfile.read(tamano))
            identificador = str(UUID(datos["correlacion_id"]))
            monto = datos["monto_cop"]
            if type(monto) is not int or monto <= 0:
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError):
            return self.responder(400, {"error": "solicitud_invalida"})

        resultado = {"correlacion_id": identificador}
        if es_proveedor:
            resultado["puntaje"] = 85 if monto >= 100000 else 20
            return self.responder(200, resultado)

        solicitud = Request(
            "http://127.0.0.1:18100/v1/riesgo",
            data=json.dumps({"correlacion_id": identificador, "monto_cop": monto}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {args.token}",
            },
        )
        resultado["modo"] = "simulado"
        try:
            with urlopen(solicitud, timeout=2) as respuesta:
                riesgo = json.load(respuesta)
            puntaje = riesgo["puntaje"]
            if riesgo["correlacion_id"] != identificador:
                raise ValueError
            if type(puntaje) is not int or not 0 <= puntaje <= 100:
                raise ValueError
        except (URLError, TimeoutError, ValueError, KeyError, TypeError):
            resultado["decision"] = "revision_manual"
            return self.responder(503, resultado)

        resultado["puntaje_externo"] = puntaje
        resultado["decision"] = (
            "bloquear" if puntaje >= 75 else "revisar" if puntaje >= 45 else "aprobar_simulado"
        )
        self.responder(200, resultado)


with ThreadingHTTPServer(("127.0.0.1", puerto), Servicio) as servidor:
    print(f"{args.modo}: http://127.0.0.1:{puerto}{ruta}", flush=True)
    servidor.serve_forever()
