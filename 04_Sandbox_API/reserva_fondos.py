"""Reserva temporal de fondos para una cuenta simulada."""

from threading import Lock


class ReservaFondos:
    def __init__(self, saldo_inicial_cop: int):
        if type(saldo_inicial_cop) is not int or saldo_inicial_cop < 0:
            raise ValueError("El saldo inicial debe ser un entero no negativo.")

        self._disponible = saldo_inicial_cop
        self._reservas: dict[str, int] = {}
        self._canceladas: dict[str, int] = {}
        self._en_recuperacion = False
        self._candado = Lock()

    def reservar(self, id_operacion: str, monto_cop: int) -> int:
        if not isinstance(id_operacion, str) or not id_operacion.strip():
            raise ValueError("Se requiere un identificador de operacion.")
        if type(monto_cop) is not int or monto_cop <= 0:
            raise ValueError("El monto debe ser un entero positivo.")

        with self._candado:
            if self._en_recuperacion:
                raise PermissionError("La cuenta esta en recuperacion.")
            if id_operacion in self._canceladas:
                raise ValueError("La operacion ya fue cancelada.")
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
    def iniciar_recuperacion(self) -> None:
        """Bloquea nuevas solicitudes de reserva para esta cuenta."""
        with self._candado:
            self._en_recuperacion = True

    def cancelar(self, id_operacion: str) -> int:
        """Devuelve el importe liberado para la operacion, en COP."""
        if not isinstance(id_operacion, str) or not id_operacion.strip():
            raise ValueError("Se requiere un identificador de operacion.")

        with self._candado:
            cancelada = self._canceladas.get(id_operacion)
            if cancelada is not None:
                return cancelada

            monto_cop = self._reservas.get(id_operacion)
            if monto_cop is None:
                raise ValueError("No existe una reserva para la operacion.")


            self._canceladas[id_operacion] = monto_cop
            del self._reservas[id_operacion]
            self._disponible += monto_cop
            return monto_cop

    def saldos(self) -> tuple[int, int]:
        """Devuelve el saldo disponible y el reservado, en COP."""
        with self._candado:
            return self._disponible, sum(self._reservas.values())
