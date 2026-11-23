"""Agrupa lecturas del replay para compartir la confirmacion en PostgreSQL."""

from collections import deque
from concurrent.futures import Future
from threading import Condition, Thread
from time import monotonic


class LotesSenales:
    def __init__(self, leer_lote, espera=0.012, max_operaciones=500):
        self._leer_lote = leer_lote
        self._espera = espera
        self._max_operaciones = max_operaciones
        self._pendientes = deque()
        self._condicion = Condition()
        self._cerrado = False
        self._hilo = Thread(target=self._procesar, name="lotes-senales", daemon=True)
        self._hilo.start()

    def siguiente(self, cantidad):
        resultado = Future()
        with self._condicion:
            if self._cerrado or len(self._pendientes) >= 256:
                raise OSError("El despachador de senales no admite otra solicitud.")
            self._pendientes.append((cantidad, resultado))
            self._condicion.notify()
        return resultado.result()

    def cerrar(self):
        with self._condicion:
            self._cerrado = True
            self._condicion.notify_all()
        self._hilo.join()

    def _procesar(self):
        while True:
            with self._condicion:
                self._condicion.wait_for(lambda: self._pendientes or self._cerrado)
                if self._cerrado and not self._pendientes:
                    return

                primera = self._pendientes.popleft()
                solicitudes = [primera]
                total = primera[0]
                limite = monotonic() + self._espera

                while total < self._max_operaciones:
                    if self._pendientes:
                        cantidad, _ = self._pendientes[0]
                        if total + cantidad > self._max_operaciones:
                            break
                        solicitudes.append(self._pendientes.popleft())
                        total += cantidad
                    else:
                        restante = limite - monotonic()
                        if restante <= 0 or self._cerrado:
                            break
                        self._condicion.wait(restante)

            try:
                lote, restantes = self._leer_lote(total)
            except Exception as error:
                for _, futuro in solicitudes:
                    futuro.set_exception(error)
                continue

            inicio = 0
            for cantidad, futuro in solicitudes:
                fin = min(inicio + cantidad, len(lote))
                futuro.set_result((lote[inicio:fin], restantes + len(lote) - fin))
                inicio = fin
