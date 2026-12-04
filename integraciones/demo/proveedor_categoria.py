"""Proveedor local de categorias de riesgo para el laboratorio."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import UUID


class Proveedor(BaseHTTPRequestHandler):
    def responder(self, codigo, datos):
        cuerpo = json.dumps(datos).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_POST(self):
        if self.path != "/v1/categoria":
            return self.responder(404, {"error": "ruta_desconocida"})

        try:
            largo = int(self.headers.get("Content-Length", "0"))
            if not 0 < largo <= 4096:
                raise ValueError
            datos = json.loads(self.rfile.read(largo))
            identificador = str(UUID(datos["correlacion_id"]))
            monto = datos["monto_cop"]
            if type(monto) is not int or monto <= 0:
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError):
            return self.responder(400, {"error": "solicitud_invalida"})

        nivel = "alto" if monto >= 100000 else "bajo"
        return self.responder(200, {"correlacion_id": identificador, "nivel": nivel})


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 18104), Proveedor) as servidor:
        print("Proveedor de categoria: http://127.0.0.1:18104/v1/categoria", flush=True)
        servidor.serve_forever()
