"""Reserva temporal de fondos para una cuenta simulada."""

from threading import Lock


class ReservaFondos:
    def __init__(self, saldo_inicial_cop: int):
        if type(saldo_inicial_cop) is not int or saldo_inicial_cop < 0:
            raise ValueError("El saldo inicial debe ser un entero no negativo.")

        self._disponible = saldo_inicial_cop
        self._reservas: dict[str, int] = {}
        self._candado = Lock()

    def reservar(self, id_operacion: str, monto_cop: int) -> int:
        if not isinstance(id_operacion, str) or not id_operacion.strip():
            raise ValueError("Se requiere un identificador de operacion.")
        if type(monto_cop) is not int or monto_cop <= 0:
            raise ValueError("El monto debe ser un entero positivo.")

        with self._candado:
            existente = self._reservas.get(id_operacion)
            if existente is not None:
                if existente != monto_cop:
                    raise ValueError("El identificador ya tiene otro monto.")
                return existente

            if monto_cop > self._disponible:
                raise ValueError("Saldo disponible insuficiente.")

            self._reservas[id_operacion] = monto_cop
            self._disponible -= monto_cop
            return monto_cop

    def saldos(self) -> tuple[int, int]:
        """Devuelve el saldo disponible y el reservado, en COP."""
        with self._candado:
            return self._disponible, sum(self._reservas.values())
