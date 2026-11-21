"""Autorizacion interna para cancelar una reserva en el sandbox."""

from dataclasses import dataclass
from typing import Mapping, Optional, Protocol

class CuentaCancelable(Protocol):
    def cancelar(self, id_operacion: str) -> int:
        ...


@dataclass(frozen=True)
class AutorizacionRecuperacion:
    id_cuenta: str
    id_operacion: str


def cancelar_reserva_autorizada(
    *,
    cuentas: Mapping[str, CuentaCancelable],
    id_cuenta: str,
    id_operacion: str,
    autorizacion: Optional[AutorizacionRecuperacion],
) -> int:
    """Recibe una autorizacion ya validada por el servidor."""
    if (
        autorizacion is None
        or autorizacion.id_cuenta != id_cuenta
        or autorizacion.id_operacion != id_operacion
    ):
        raise PermissionError("Cancelacion no autorizada.")

    cuenta = cuentas.get(id_cuenta)
    if cuenta is None:
        raise PermissionError("Cancelacion no autorizada.")

    return cuenta.cancelar(id_operacion)
