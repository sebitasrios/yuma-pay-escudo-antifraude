"""Senales persistentes para la reproduccion cronologica del sandbox."""

from datetime import datetime
from uuid import UUID

from linea_base import SALIDAS


class SenalesPostgres:
    """Calcula y guarda un lote en una transaccion de PostgreSQL."""

    def __init__(self, conectar, flujo):
        self._conectar = conectar
        self._flujo = UUID(str(flujo))

    def calcular(self, id_transaccion, id_cliente, fecha_hora, tipo_operacion, monto_cop):
        return self.calcular_lote([
            (id_transaccion, id_cliente, fecha_hora, tipo_operacion, monto_cop)
        ])[0]

    def calcular_lote(self, operaciones):
        import psycopg

        parametros = []
        for id_transaccion, id_cliente, fecha_hora, tipo_operacion, monto_cop in operaciones:
            fecha = datetime.fromisoformat(fecha_hora)
            if fecha.tzinfo is not None:
                raise ValueError("Usa la hora local sin desplazamiento del CSV.")
            parametros.append((
                self._flujo, id_transaccion, id_cliente, fecha,
                tipo_operacion in SALIDAS, monto_cop,
            ))

        if not parametros:
            return []

        resultados = []
        try:
            with self._conectar() as conexion:
                for operacion in parametros:
                    fila = conexion.execute(
                        """
                        SELECT n_salidas_60min, acumulado_dia_cop
                        FROM antifraude.registrar_operacion(%s, %s, %s, %s, %s, %s)
                        """,
                        operacion,
                    ).fetchone()
                    if fila is None:
                        raise OSError("PostgreSQL no devolvio las senales de la operacion.")
                    resultados.append(fila)
        except psycopg.Error as error:
            raise OSError("PostgreSQL no pudo calcular las senales.") from error

        return resultados
