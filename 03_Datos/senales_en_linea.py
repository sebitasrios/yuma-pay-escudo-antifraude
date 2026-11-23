"""Senales causales para la reproduccion cronologica del sandbox."""

from collections import deque
from datetime import datetime, timedelta
from threading import Lock

from linea_base import SALIDAS


class SenalesEnLinea:
    def __init__(self):
        self._por_cliente = {}
        self._procesadas = {}
        self._ultima_clave = None
        self._candado = Lock()

    def calcular(self, id_transaccion, id_cliente, fecha_hora, tipo_operacion, monto_cop):
        fecha = datetime.fromisoformat(fecha_hora)
        if fecha.tzinfo is not None:
            raise ValueError("Usa la hora local sin desplazamiento del CSV.")

        clave = (fecha, id_transaccion)
        entrada = (id_cliente, fecha, tipo_operacion, monto_cop)
        with self._candado:
            anterior = self._procesadas.get(id_transaccion)
            if anterior is not None:
                datos, resultado = anterior
                if datos != entrada:
                    raise ValueError("El identificador ya existe con otros datos.")
                return resultado

            if self._ultima_clave is not None and clave < self._ultima_clave:
                raise ValueError("Transaccion fuera del orden cronologico.")

            resultado = (0, 0)
            if tipo_operacion in SALIDAS:
                ventana, dia, acumulado = self._por_cliente.get(
                    id_cliente, (None, None, 0)
                )
                if ventana is None:
                    ventana = deque()
                limite = fecha - timedelta(minutes=60)
                while ventana and ventana[0] <= limite:
                    ventana.popleft()
                ventana.append(fecha)
                if dia != fecha.date():
                    acumulado = 0
                acumulado += monto_cop
                resultado = (len(ventana), acumulado)
                self._por_cliente[id_cliente] = (ventana, fecha.date(), acumulado)

            self._procesadas[id_transaccion] = (entrada, resultado)
            self._ultima_clave = clave
            return resultado
