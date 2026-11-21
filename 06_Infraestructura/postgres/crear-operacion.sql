BEGIN;

CREATE SCHEMA operacion;

CREATE TABLE operacion.cuentas (
    id_cuenta text PRIMARY KEY,
    saldo_disponible_cop bigint NOT NULL CHECK (saldo_disponible_cop >= 0),
    en_recuperacion boolean NOT NULL DEFAULT false
);

CREATE TABLE operacion.reservas (
    id_cuenta text NOT NULL REFERENCES operacion.cuentas (id_cuenta),
    id_operacion text NOT NULL,
    monto_cop bigint NOT NULL CHECK (monto_cop > 0),
    estado text NOT NULL DEFAULT 'activa' CHECK (estado IN ('activa', 'cancelada')),
    PRIMARY KEY (id_cuenta, id_operacion)
);

COMMIT;
