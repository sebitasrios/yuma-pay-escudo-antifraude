BEGIN;

ALTER TABLE operacion.eventos_cancelacion
    ADD COLUMN IF NOT EXISTS wazuh_entregado_en timestamptz,
    ADD COLUMN IF NOT EXISTS s3_entregado_en timestamptz;

CREATE INDEX IF NOT EXISTS eventos_cancelacion_wazuh_pendientes
    ON operacion.eventos_cancelacion (ocurrido_en, id_evento)
    WHERE wazuh_entregado_en IS NULL;

CREATE INDEX IF NOT EXISTS eventos_cancelacion_s3_pendientes
    ON operacion.eventos_cancelacion (ocurrido_en, id_evento)
    WHERE s3_entregado_en IS NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles WHERE rolname = 'yuma_publicador_auditoria'
    ) THEN
        CREATE ROLE yuma_publicador_auditoria NOLOGIN;
    END IF;
END;
$$;

GRANT USAGE ON SCHEMA operacion TO yuma_publicador_auditoria;

GRANT SELECT (
    id_evento, monto_cop, ocurrido_en, wazuh_entregado_en, s3_entregado_en
), UPDATE (
    wazuh_entregado_en, s3_entregado_en
)
ON operacion.eventos_cancelacion TO yuma_publicador_auditoria;

COMMIT;
