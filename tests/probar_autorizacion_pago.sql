BEGIN;
INSERT INTO operacion.cuentas (id_cuenta, saldo_disponible_cop)
VALUES ('cuenta-prueba-pago', 100000);

SET LOCAL ROLE yuma_pagos_api;

DO $$
DECLARE
    cuenta text := 'cuenta-prueba-pago';
BEGIN
    IF operacion.autorizar_pago(cuenta, 'aprobada', 20000, 'aprobar') <> 'aprobar'
       OR operacion.autorizar_pago(cuenta, 'desafiada', 10000, 'desafiar') <> 'desafiar'
       OR operacion.autorizar_pago(cuenta, 'retenida', 10000, 'retener') <> 'retener'
       OR operacion.autorizar_pago(cuenta, 'rechazada', 10000, 'rechazar') <> 'rechazar' THEN
        RAISE EXCEPTION 'Decision inesperada.';
    END IF;

    IF operacion.autorizar_pago(cuenta, 'aprobada', 20000, 'rechazar') <> 'aprobar' THEN
        RAISE EXCEPTION 'El reintento cambio la decision original.';
    END IF;

    BEGIN
        PERFORM operacion.autorizar_pago(cuenta, 'aprobada', 21000, 'aprobar');
        RAISE EXCEPTION 'Se acepto un monto distinto para el mismo ID.';
    EXCEPTION WHEN SQLSTATE 'P2001' THEN
        NULL;
    END;

    BEGIN
        PERFORM operacion.autorizar_pago(cuenta, 'sin-saldo', 90000, 'aprobar');
        RAISE EXCEPTION 'Se acepto un pago sin saldo.';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'Saldo disponible insuficiente.' THEN RAISE; END IF;
    END;

    IF has_table_privilege('operacion.cuentas', 'UPDATE')
       OR has_table_privilege('operacion.reservas', 'INSERT')
       OR has_table_privilege('operacion.autorizaciones_pago', 'INSERT')
       OR has_function_privilege('operacion.reservar_fondos(text,text,bigint)', 'EXECUTE') THEN
        RAISE EXCEPTION 'El rol de pagos tiene permisos directos.';
    END IF;
END;
$$;

RESET ROLE;

DO $$
BEGIN
    IF (SELECT saldo_disponible_cop FROM operacion.cuentas
        WHERE id_cuenta = 'cuenta-prueba-pago') <> 80000
       OR (SELECT count(*) FROM operacion.reservas
           WHERE id_cuenta = 'cuenta-prueba-pago') <> 1
       OR NOT EXISTS (SELECT 1 FROM operacion.reservas
                      WHERE id_cuenta = 'cuenta-prueba-pago'
                        AND id_operacion = 'aprobada'
                        AND monto_cop = 20000 AND estado = 'activa')
       OR (SELECT count(*) FROM operacion.autorizaciones_pago
           WHERE id_cuenta = 'cuenta-prueba-pago') <> 4 THEN
        RAISE EXCEPTION 'Saldo, reserva o decisiones inconsistentes.';
    END IF;
END;
$$;

ROLLBACK;
