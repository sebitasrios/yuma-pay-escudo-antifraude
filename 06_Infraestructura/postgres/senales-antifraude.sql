BEGIN;

CREATE SCHEMA IF NOT EXISTS antifraude;

CREATE TABLE IF NOT EXISTS antifraude.operaciones_observadas (
    flujo uuid NOT NULL,
    id_transaccion text NOT NULL,
    id_cliente text NOT NULL,
    fecha_hora timestamp NOT NULL,
    es_salida boolean NOT NULL,
    monto_cop bigint NOT NULL CHECK (monto_cop >= 0),
    n_salidas_60min bigint NOT NULL,
    acumulado_dia_cop bigint NOT NULL,
    PRIMARY KEY (flujo, id_transaccion)
);

CREATE INDEX IF NOT EXISTS operaciones_cliente_fecha
    ON antifraude.operaciones_observadas (flujo, id_cliente, fecha_hora)
    WHERE es_salida;

CREATE INDEX IF NOT EXISTS operaciones_orden_flujo
    ON antifraude.operaciones_observadas (flujo, fecha_hora DESC, id_transaccion COLLATE "C" DESC);

CREATE OR REPLACE FUNCTION antifraude.registrar_operacion(
    p_flujo uuid,
    p_transaccion text,
    p_cliente text,
    p_fecha timestamp,
    p_es_salida boolean,
    p_monto bigint
)
RETURNS TABLE (n_salidas_60min bigint, acumulado_dia_cop bigint)
LANGUAGE plpgsql
SET search_path TO pg_catalog, pg_temp
AS $$
DECLARE
    anterior antifraude.operaciones_observadas%ROWTYPE;
    ultima_fecha timestamp;
    ultima_transaccion text;
    cantidad bigint := 0;
    acumulado bigint := 0;
BEGIN
    IF p_flujo IS NULL OR p_transaccion IS NULL OR btrim(p_transaccion) = ''
       OR p_cliente IS NULL OR btrim(p_cliente) = '' OR p_fecha IS NULL
       OR NOT isfinite(p_fecha) OR p_es_salida IS NULL
       OR p_monto IS NULL OR p_monto < 0 THEN
        RAISE EXCEPTION 'Operacion invalida' USING ERRCODE = '22023';
    END IF;

    -- Serializa cada reproduccion historica entre procesos.
    PERFORM pg_advisory_xact_lock(hashtextextended('yuma-senales:' || p_flujo::text, 0));

    SELECT o.* INTO anterior
    FROM antifraude.operaciones_observadas AS o
    WHERE o.flujo = p_flujo AND o.id_transaccion = p_transaccion;

    IF FOUND THEN
        IF (anterior.id_cliente, anterior.fecha_hora, anterior.es_salida, anterior.monto_cop)
           IS DISTINCT FROM (p_cliente, p_fecha, p_es_salida, p_monto) THEN
            RAISE EXCEPTION 'El identificador ya existe con otros datos' USING ERRCODE = '22023';
        END IF;

        RETURN QUERY SELECT anterior.n_salidas_60min, anterior.acumulado_dia_cop;
        RETURN;
    END IF;

    SELECT o.fecha_hora, o.id_transaccion INTO ultima_fecha, ultima_transaccion
    FROM antifraude.operaciones_observadas AS o
    WHERE o.flujo = p_flujo
    ORDER BY o.fecha_hora DESC, o.id_transaccion COLLATE "C" DESC
    LIMIT 1;

    IF FOUND AND (p_fecha, p_transaccion COLLATE "C")
                 < (ultima_fecha, ultima_transaccion COLLATE "C") THEN
        RAISE EXCEPTION 'Transaccion fuera del orden cronologico' USING ERRCODE = '22023';
    END IF;

    IF p_es_salida THEN
        SELECT count(*) + 1 INTO cantidad
        FROM antifraude.operaciones_observadas AS o
        WHERE o.flujo = p_flujo AND o.id_cliente = p_cliente AND o.es_salida
          AND o.fecha_hora > p_fecha - interval '60 minutes';

        SELECT coalesce(sum(o.monto_cop), 0) + p_monto INTO acumulado
        FROM antifraude.operaciones_observadas AS o
        WHERE o.flujo = p_flujo AND o.id_cliente = p_cliente AND o.es_salida
          AND o.fecha_hora >= date_trunc('day', p_fecha);
    END IF;

    INSERT INTO antifraude.operaciones_observadas
    VALUES (p_flujo, p_transaccion, p_cliente, p_fecha, p_es_salida, p_monto, cantidad, acumulado);

    RETURN QUERY SELECT cantidad, acumulado;
END;
$$;

REVOKE ALL ON SCHEMA antifraude FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION
    antifraude.registrar_operacion(uuid, text, text, timestamp, boolean, bigint)
FROM PUBLIC;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'yuma_senales_owner') THEN
        CREATE ROLE yuma_senales_owner NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'yuma_senales_api') THEN
        CREATE ROLE yuma_senales_api NOLOGIN;
    END IF;
END;
$$;

GRANT USAGE ON SCHEMA antifraude TO yuma_senales_owner, yuma_senales_api;
GRANT SELECT, INSERT ON antifraude.operaciones_observadas TO yuma_senales_owner;

ALTER FUNCTION antifraude.registrar_operacion(uuid, text, text, timestamp, boolean, bigint)
    OWNER TO yuma_senales_owner;
ALTER FUNCTION antifraude.registrar_operacion(uuid, text, text, timestamp, boolean, bigint)
    SECURITY DEFINER;

GRANT EXECUTE ON FUNCTION
    antifraude.registrar_operacion(uuid, text, text, timestamp, boolean, bigint)
TO yuma_senales_api;

COMMIT;
