CREATE FUNCTION operacion.cancelar_reserva(
    p_id_cuenta text,
    p_id_operacion text
) RETURNS bigint
LANGUAGE plpgsql
AS $$
DECLARE
    reserva operacion.reservas%ROWTYPE;
    cuenta_en_recuperacion boolean;
BEGIN
    IF p_id_operacion IS NULL OR btrim(p_id_operacion) = '' THEN
        RAISE EXCEPTION 'Se requiere un identificador de operacion.';
    END IF;

    SELECT en_recuperacion INTO cuenta_en_recuperacion
    FROM operacion.cuentas
    WHERE id_cuenta = p_id_cuenta
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'La cuenta no existe.';
    END IF;

    IF NOT cuenta_en_recuperacion THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'La cuenta ya no esta en recuperacion.';
    END IF;

    SELECT * INTO reserva
    FROM operacion.reservas
    WHERE id_cuenta = p_id_cuenta AND id_operacion = p_id_operacion;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'No existe una reserva para la operacion.';
    END IF;
    IF reserva.estado = 'cancelada' THEN
        RETURN reserva.monto_cop;
    END IF;

    UPDATE operacion.reservas
    SET estado = 'cancelada'
    WHERE id_cuenta = p_id_cuenta AND id_operacion = p_id_operacion;

    UPDATE operacion.cuentas
    SET saldo_disponible_cop = saldo_disponible_cop + reserva.monto_cop
    WHERE id_cuenta = p_id_cuenta;

    RETURN reserva.monto_cop;
END;
$$;
