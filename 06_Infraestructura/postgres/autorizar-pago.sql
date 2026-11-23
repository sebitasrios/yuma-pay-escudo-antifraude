BEGIN;

CREATE TABLE operacion.autorizaciones_pago (
    id_cuenta text NOT NULL REFERENCES operacion.cuentas (id_cuenta),
    id_operacion text NOT NULL,
    monto_cop bigint NOT NULL CHECK (monto_cop > 0),
    decision text NOT NULL CHECK (decision IN ('aprobar', 'desafiar', 'retener', 'rechazar')),
    decidido_en timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id_cuenta, id_operacion)
);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'yuma_pagos_owner') THEN
        CREATE ROLE yuma_pagos_owner NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'yuma_pagos_api') THEN
        CREATE ROLE yuma_pagos_api NOLOGIN;
    END IF;
END;
$$;

GRANT USAGE ON SCHEMA operacion TO yuma_pagos_owner, yuma_pagos_api;
GRANT SELECT, UPDATE (saldo_disponible_cop) ON operacion.cuentas TO yuma_pagos_owner;
GRANT SELECT, INSERT ON operacion.reservas TO yuma_pagos_owner;
GRANT SELECT, INSERT ON operacion.autorizaciones_pago TO yuma_pagos_owner;
GRANT EXECUTE ON FUNCTION operacion.reservar_fondos(text, text, bigint) TO yuma_pagos_owner;

CREATE FUNCTION operacion.autorizar_pago(
    p_cuenta text, p_operacion text, p_monto bigint, p_decision text
) RETURNS text
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO pg_catalog, pg_temp
AS $$
DECLARE
    anterior operacion.autorizaciones_pago%ROWTYPE;
BEGIN
    IF p_cuenta IS NULL OR btrim(p_cuenta) = ''
       OR p_operacion IS NULL OR btrim(p_operacion) = ''
       OR p_monto IS NULL OR p_monto <= 0
       OR p_decision IS NULL OR p_decision NOT IN ('aprobar', 'desafiar', 'retener', 'rechazar') THEN
        RAISE EXCEPTION 'Solicitud de autorizacion invalida.' USING ERRCODE = '22023';
    END IF;

    PERFORM 1 FROM operacion.cuentas WHERE id_cuenta = p_cuenta FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'La cuenta no existe.' USING ERRCODE = 'P2002';
    END IF;

    SELECT * INTO anterior FROM operacion.autorizaciones_pago
    WHERE id_cuenta = p_cuenta AND id_operacion = p_operacion;
    IF FOUND THEN
        IF anterior.monto_cop <> p_monto THEN
            RAISE EXCEPTION 'El identificador ya tiene otro monto.' USING ERRCODE = 'P2001';
        END IF;
        RETURN anterior.decision;
    END IF;

    IF EXISTS (
        SELECT 1 FROM operacion.reservas
        WHERE id_cuenta = p_cuenta AND id_operacion = p_operacion
    ) THEN
        RAISE EXCEPTION 'Ya existe una reserva sin autorizacion asociada.' USING ERRCODE = 'P2001';
    END IF;

    IF p_decision = 'aprobar' THEN
        PERFORM operacion.reservar_fondos(p_cuenta, p_operacion, p_monto);
    END IF;

    INSERT INTO operacion.autorizaciones_pago (id_cuenta, id_operacion, monto_cop, decision)
    VALUES (p_cuenta, p_operacion, p_monto, p_decision);
    RETURN p_decision;
END;
$$;

ALTER FUNCTION operacion.autorizar_pago(text, text, bigint, text) OWNER TO yuma_pagos_owner;
REVOKE ALL ON FUNCTION operacion.autorizar_pago(text, text, bigint, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION operacion.reservar_fondos(text, text, bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION operacion.autorizar_pago(text, text, bigint, text) TO yuma_pagos_api;

COMMIT;
