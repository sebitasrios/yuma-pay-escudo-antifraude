BEGIN;

ALTER TABLE operacion.eventos_cancelacion
    ADD COLUMN IF NOT EXISTS wazuh_reserva uuid,
    ADD COLUMN IF NOT EXISTS wazuh_reserva_hasta timestamptz,
    ADD COLUMN IF NOT EXISTS s3_reserva uuid,
    ADD COLUMN IF NOT EXISTS s3_reserva_hasta timestamptz;

GRANT SELECT (
    wazuh_reserva, wazuh_reserva_hasta, s3_reserva, s3_reserva_hasta
), UPDATE (
    wazuh_reserva, wazuh_reserva_hasta, s3_reserva, s3_reserva_hasta
)
ON operacion.eventos_cancelacion TO yuma_publicador_auditoria;

COMMIT;
