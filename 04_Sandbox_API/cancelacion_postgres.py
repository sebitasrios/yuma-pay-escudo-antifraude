"""Adaptador interno de cancelaciones para PostgreSQL."""


class CancelacionPostgres:
    def __init__(self, id_cuenta: str, conectar):
        """Recibe una fabrica que abre una nueva conexion de psycopg."""
        self._id_cuenta = id_cuenta
        self._conectar = conectar

    def cancelar(self, id_operacion: str) -> int:
        with self._conectar() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(
                    "SELECT operacion.cancelar_reserva(%s, %s)",
                    (self._id_cuenta, id_operacion),
                )
                (importe,) = cursor.fetchone()
        return importe
