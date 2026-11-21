"""Adaptador interno de cancelaciones para PostgreSQL."""


class CancelacionPostgres:
    def __init__(self, id_cuenta: str, conectar):
        """Recibe una fabrica que abre una nueva conexion de psycopg."""
        self._id_cuenta = id_cuenta
        self._conectar = conectar

    def puede_aprobar_cancelacion(self, id_operacion: str) -> bool:
        with self._conectar() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute(
                    """SELECT EXISTS (
                           SELECT 1
                           FROM operacion.cuentas c
                           JOIN operacion.reservas r USING (id_cuenta)
                           WHERE c.id_cuenta = %s
                             AND r.id_operacion = %s
                             AND c.en_recuperacion
                             AND r.estado = 'activa'
                       )""",
                    (self._id_cuenta, id_operacion),
                )
                (aprobable,) = cursor.fetchone()
        return aprobable

    def cancelar(self, id_operacion: str) -> int:
        from psycopg.errors import InsufficientPrivilege

        try:
            with self._conectar() as conexion:
                with conexion.cursor() as cursor:
                    cursor.execute(
                        "SELECT operacion.cancelar_reserva(%s, %s)",
                        (self._id_cuenta, id_operacion),
                    )
                    (importe,) = cursor.fetchone()
        except InsufficientPrivilege as error:
            raise PermissionError("Cancelacion no autorizada.") from error
        return importe
