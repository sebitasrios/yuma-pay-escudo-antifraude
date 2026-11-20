"""Politica de acceso a acciones sensibles del sandbox."""


def evaluar_acceso(
    *,
    sesion_valida: bool,
    tiene_permiso: bool,
    dispositivo_reconocido: bool,
    verificacion_adicional_valida: bool,
) -> str:
    """Evalua estados que debe determinar el servidor."""
    if sesion_valida is not True or tiene_permiso is not True:
        return "denegar"

    if dispositivo_reconocido is True or verificacion_adicional_valida is True:
        return "permitir"

    return "exigir_verificacion"
