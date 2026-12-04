"""Conectores HTTP opcionales del sandbox de pagos."""
import json
import logging
import os
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import NAMESPACE_URL, uuid5

LOG = logging.getLogger(__name__)
ERRORES_EXTERNOS = (OSError, ValueError, KeyError, TypeError, AttributeError)


class SinRedirecciones(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def url_local(nombre):
    valor = os.environ.get(nombre, "")
    if valor:
        partes = urlsplit(valor)
        if (
            partes.scheme != "http"
            or partes.hostname not in {"127.0.0.1", "localhost", "host.docker.internal"}
            or partes.username is not None
            or partes.password is not None
            or partes.fragment
        ):
            raise ValueError(f"{nombre} requiere una URL HTTP local del laboratorio.")
    return valor


def enviar(url, datos, token=""):
    cabeceras = {"Content-Type": "application/json"}
    if token:
        cabeceras["Authorization"] = f"Bearer {token}"
    peticion = Request(url, json.dumps(datos).encode(), cabeceras, method="POST")
    with build_opener(SinRedirecciones()).open(peticion, timeout=0.5) as respuesta:
        contenido = respuesta.read(16385)
    if len(contenido) > 16384:
        raise ValueError("Respuesta externa demasiado grande.")
    return json.loads(contenido)


class IntegracionPagos:
    def __init__(self):
        self.proveedor = os.environ.get("YUMA_RIESGO_PROVEEDOR", "")
        self.riesgo_url = url_local("YUMA_RIESGO_URL")
        self.riesgo_token = os.environ.get("YUMA_RIESGO_TOKEN", "")
        self.webhook_url = url_local("YUMA_DECISION_WEBHOOK")
        if self.proveedor not in {"", "puntaje", "categoria", "opa"}:
            raise ValueError("Proveedor invalido: usa puntaje, categoria u opa.")
        if bool(self.proveedor) != bool(self.riesgo_url):
            raise ValueError("Configura juntos YUMA_RIESGO_PROVEEDOR y YUMA_RIESGO_URL.")

    @property
    def habilitada(self):
        return bool(self.proveedor or self.webhook_url)

    def evaluar(self, cuenta, identificador, monto, decision_interna):
        clave = json.dumps(["yumapay", cuenta, identificador])
        correlacion = str(uuid5(NAMESPACE_URL, clave))

        if decision_interna != "aprobar" or not self.proveedor:
            return correlacion, decision_interna, "reglas_internas"

        datos = {"correlacion_id": correlacion, "monto_cop": monto}
        try:
            entrada = {"input": datos} if self.proveedor == "opa" else datos
            respuesta = enviar(self.riesgo_url, entrada, self.riesgo_token)
            if self.proveedor == "opa":
                respuesta = respuesta["result"]
            if respuesta["correlacion_id"] != correlacion:
                raise ValueError("ID de correlacion distinto.")

            if self.proveedor == "puntaje":
                puntaje = respuesta["puntaje"]
                if type(puntaje) is not int or not 0 <= puntaje <= 100:
                    raise ValueError("Puntaje invalido.")
                nivel = "alto" if puntaje >= 75 else "bajo"
            else:
                nivel = respuesta["nivel"]
                if nivel not in {"alto", "bajo"}:
                    raise ValueError("Nivel invalido.")
        except ERRORES_EXTERNOS as error:
            LOG.warning(
                "Riesgo externo no disponible id=%s tipo=%s",
                correlacion, type(error).__name__,
            )
            return correlacion, "desafiar", "proveedor_no_disponible"

        decision = "desafiar" if nivel == "alto" else "aprobar"
        return correlacion, decision, "riesgo_externo_" + nivel

    def publicar(self, evento):
        if not self.webhook_url:
            return
        try:
            recibo = enviar(self.webhook_url, evento)
            if (
                recibo.get("recibido") is not True
                or recibo.get("correlacion_id") != evento["correlacion_id"]
                or recibo.get("decision") != evento["decision"]
            ):
                raise ValueError("Acuse de recepcion invalido.")
        except ERRORES_EXTERNOS as error:
            LOG.warning(
                "Webhook no confirmado id=%s tipo=%s",
                evento["correlacion_id"], type(error).__name__,
            )
