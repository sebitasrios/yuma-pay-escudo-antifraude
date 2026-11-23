BEGIN;

CREATE OR REPLACE FUNCTION operacion.resultado_autorizar_pago(
    p_cuenta text, p_operacion text, p_monto bigint, p_decision text
) RETURNS TABLE (decision text, error_codigo text)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path TO pg_catalog, pg_temp
AS $$
BEGIN
    decision := operacion.autorizar_pago(p_cuenta, p_operacion, p_monto, p_decision);
    error_codigo := NULL;
    RETURN NEXT;
EXCEPTION
    WHEN SQLSTATE 'P2001' OR SQLSTATE 'P2002' OR SQLSTATE 'P0001' THEN
        decision := NULL;
        error_codigo := SQLSTATE;
        RETURN NEXT;
END;
$$;

REVOKE ALL ON FUNCTION
    operacion.resultado_autorizar_pago(text, text, bigint, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION
    operacion.resultado_autorizar_pago(text, text, bigint, text) TO yuma_pagos_api;

COMMIT;
