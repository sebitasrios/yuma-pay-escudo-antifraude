CREATE FUNCTION operacion.reservar_fondos(
    p_id_cuenta text,
    p_id_operacion text,
    p_monto_cop bigint
) RETURNS bigint
LANGUAGE plpgsql
AS $$
DECLARE
    cuenta operacion.cuentas%ROWTYPE;
    reserva operacion.reservas%ROWTYPE;
BEGIN
    IF p_id_operacion IS NULL OR btrim(p_id_operacion) = '' THEN
        RAISE EXCEPTION 'Se requiere un identificador de operacion.';
    END IF;
    IF p_monto_cop IS NULL OR p_monto_cop <= 0 THEN
        RAISE EXCEPTION 'El monto debe ser positivo.';
    END IF;

    SELECT * INTO cuenta
    FROM operacion.cuentas
    WHERE id_cuenta = p_id_cuenta
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'La cuenta no existe.';
    END IF;
    IF cuenta.en_recuperacion THEN
        RAISE EXCEPTION 'La cuenta esta en recuperacion.';
    END IF;

    SELECT * INTO reserva
    FROM operacion.reservas
    WHERE id_cuenta = p_id_cuenta AND id_operacion = p_id_operacion;

    IF FOUND THEN
        IF reserva.estado = 'cancelada' THEN
            RAISE EXCEPTION 'La operacion ya fue cancelada.';
        END IF;
        IF reserva.monto_cop <> p_monto_cop THEN
            RAISE EXCEPTION 'El identificador ya tiene otro monto.';
        END IF;
        RETURN reserva.monto_cop;
    END IF;

    IF p_monto_cop > cuenta.saldo_disponible_cop THEN
        RAISE EXCEPTION 'Saldo disponible insuficiente.';
    END IF;

    UPDATE operacion.cuentas
    SET saldo_disponible_cop = saldo_disponible_cop - p_monto_cop
    WHERE id_cuenta = p_id_cuenta;

    INSERT INTO operacion.reservas (id_cuenta, id_operacion, monto_cop)
    VALUES (p_id_cuenta, p_id_operacion, p_monto_cop);

    RETURN p_monto_cop;
END;
$$;
