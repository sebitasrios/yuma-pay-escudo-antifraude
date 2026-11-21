BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'yuma_boveda_owner') THEN
        CREATE ROLE yuma_boveda_owner NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'yuma_boveda_api') THEN
        CREATE ROLE yuma_boveda_api LOGIN;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA operacion TO yuma_boveda_owner, yuma_boveda_api;

GRANT SELECT (id_cuenta, en_recuperacion, saldo_disponible_cop),
      UPDATE (saldo_disponible_cop)
ON operacion.cuentas TO yuma_boveda_owner;

GRANT SELECT, UPDATE (estado)
ON operacion.reservas TO yuma_boveda_owner;

GRANT SELECT (id_cuenta, en_recuperacion)
ON operacion.cuentas TO yuma_boveda_api;

GRANT SELECT (id_cuenta, id_operacion, estado)
ON operacion.reservas TO yuma_boveda_api;

ALTER FUNCTION operacion.cancelar_reserva(text, text)
    OWNER TO yuma_boveda_owner;
ALTER FUNCTION operacion.cancelar_reserva(text, text)
    SET search_path TO pg_catalog, pg_temp;
ALTER FUNCTION operacion.cancelar_reserva(text, text)
    SECURITY DEFINER;

REVOKE EXECUTE ON FUNCTION operacion.cancelar_reserva(text, text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION operacion.reservar_fondos(text, text, bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION operacion.cancelar_reserva(text, text) TO yuma_boveda_api;

COMMIT;
