BEGIN;

CREATE TABLE operacion.eventos_cancelacion (
    id_evento uuid PRIMARY KEY DEFAULT pg_catalog.gen_random_uuid(),
    id_cuenta text NOT NULL,
    id_operacion text NOT NULL,
    monto_cop bigint NOT NULL CHECK (monto_cop > 0),
    ocurrido_en timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (id_cuenta, id_operacion)
);

CREATE FUNCTION operacion.registrar_evento_cancelacion()
RETURNS trigger
LANGUAGE plpgsql
SET search_path TO pg_catalog, pg_temp
AS $$
BEGIN
    INSERT INTO operacion.eventos_cancelacion (id_cuenta, id_operacion, monto_cop)
    VALUES (NEW.id_cuenta, NEW.id_operacion, NEW.monto_cop);
    RETURN NEW;
END;
$$;

CREATE TRIGGER reserva_cancelada
AFTER UPDATE OF estado ON operacion.reservas
FOR EACH ROW
WHEN (OLD.estado = 'activa' AND NEW.estado = 'cancelada')
EXECUTE FUNCTION operacion.registrar_evento_cancelacion();

REVOKE ALL ON operacion.eventos_cancelacion FROM PUBLIC, yuma_boveda_api;
REVOKE EXECUTE ON FUNCTION operacion.registrar_evento_cancelacion() FROM PUBLIC;
GRANT INSERT (id_cuenta, id_operacion, monto_cop)
    ON operacion.eventos_cancelacion TO yuma_boveda_owner;

COMMIT;
