SELECT
    COUNT(*) FILTER (WHERE wazuh_entregado_en IS NULL) AS wazuh_pendientes,
    COUNT(*) FILTER (
        WHERE wazuh_entregado_en IS NULL
          AND ocurrido_en < CURRENT_TIMESTAMP - INTERVAL '5 minutes'
    ) AS wazuh_atrasados,
    COUNT(*) FILTER (WHERE s3_entregado_en IS NULL) AS s3_pendientes,
    COUNT(*) FILTER (
        WHERE s3_entregado_en IS NULL
          AND ocurrido_en < CURRENT_TIMESTAMP - INTERVAL '5 minutes'
    ) AS s3_atrasados
FROM operacion.eventos_cancelacion
WHERE wazuh_entregado_en IS NULL OR s3_entregado_en IS NULL;
