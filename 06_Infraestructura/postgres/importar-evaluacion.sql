BEGIN;

CREATE SCHEMA evaluacion;

CREATE TABLE evaluacion.clientes (
    id_cliente text PRIMARY KEY,
    tipo_cliente text,
    departamento text,
    rango_edad text,
    fecha_vinculacion date,
    cuenta_mula_confirmada boolean,
    canal_vinculacion text
);

CREATE TABLE evaluacion.transacciones (
    id_transaccion text PRIMARY KEY,
    fecha_hora timestamp NOT NULL,
    id_cliente text NOT NULL REFERENCES evaluacion.clientes (id_cliente),
    tipo_operacion text,
    canal text,
    monto_cop bigint NOT NULL,
    saldo_antes_cop bigint,
    id_destino text,
    tipo_destino text,
    destino_nuevo boolean,
    id_dispositivo text,
    dispositivo_nuevo boolean,
    cambio_clave_24h boolean,
    cambio_sim_48h boolean,
    departamento_ip text,
    ip_departamento_distinto boolean,
    antiguedad_cuenta_dias integer,
    es_fraude boolean NOT NULL,
    modalidad_fraude text
);

CREATE TABLE evaluacion.eventos_app (
    id_evento text PRIMARY KEY,
    fecha_hora timestamp NOT NULL,
    id_cliente text NOT NULL REFERENCES evaluacion.clientes (id_cliente),
    tipo_evento text,
    id_dispositivo text,
    sistema_operativo text,
    departamento_ip text,
    resultado text
);

CREATE TABLE evaluacion.alertas (
    id_alerta text PRIMARY KEY,
    id_transaccion text NOT NULL REFERENCES evaluacion.transacciones (id_transaccion),
    id_cliente text NOT NULL REFERENCES evaluacion.clientes (id_cliente),
    fecha_hora_alerta timestamp,
    reglas_activadas text,
    severidad text,
    estado text,
    minutos_hasta_revision numeric,
    decision_analista text,
    accion text
);

CREATE TABLE evaluacion.reglas_vigentes (
    id_regla text PRIMARY KEY,
    nombre text,
    descripcion text,
    condicion text,
    severidad text,
    modalidad_objetivo text,
    ultima_modificacion date
);

CREATE TABLE evaluacion.diccionario_de_datos (
    archivo text,
    campo text,
    tipo text,
    descripcion text,
    ejemplo text
);

\copy evaluacion.clientes FROM '/datos/clientes.csv' WITH (FORMAT csv, HEADER MATCH)
\copy evaluacion.transacciones FROM '/datos/transacciones.csv' WITH (FORMAT csv, HEADER MATCH)
\copy evaluacion.eventos_app FROM '/datos/eventos_app.csv' WITH (FORMAT csv, HEADER MATCH)
\copy evaluacion.alertas FROM '/datos/alertas.csv' WITH (FORMAT csv, HEADER MATCH)
\copy evaluacion.reglas_vigentes FROM '/datos/reglas_vigentes.csv' WITH (FORMAT csv, HEADER MATCH)
\copy evaluacion.diccionario_de_datos FROM '/datos/diccionario_de_datos.csv' WITH (FORMAT csv, HEADER MATCH)

COMMIT;

SELECT 'clientes' AS tabla, count(*) AS filas FROM evaluacion.clientes
UNION ALL SELECT 'transacciones', count(*) FROM evaluacion.transacciones
UNION ALL SELECT 'eventos_app', count(*) FROM evaluacion.eventos_app
UNION ALL SELECT 'alertas', count(*) FROM evaluacion.alertas
UNION ALL SELECT 'reglas_vigentes', count(*) FROM evaluacion.reglas_vigentes
UNION ALL SELECT 'diccionario_de_datos', count(*) FROM evaluacion.diccionario_de_datos;
