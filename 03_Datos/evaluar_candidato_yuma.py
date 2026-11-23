"""Compara un candidato experimental con las reglas de Yuma Pay por fecha."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn import config_context
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_curve

from linea_base import agregar_variables, aplicar_reglas


SENALES = (
    "monto_cop", "saldo_antes_cop", "hora", "n_salidas_60min",
    "acumulado_dia_cop", "destino_nuevo", "dispositivo_nuevo",
    "cambio_clave_24h", "cambio_sim_48h", "ip_departamento_distinto",
    "antiguedad_cuenta_dias",
)


def indicadores(fraude, alerta):
    vp = int(np.count_nonzero(fraude & alerta))
    fp = int(np.count_nonzero(~fraude & alerta))
    total_fraude = int(np.count_nonzero(fraude))
    return {
        "transacciones": len(fraude),
        "fraudes": total_fraude,
        "alertas": vp + fp,
        "fraudes_detectados": vp,
        "falsas_alertas": fp,
        "deteccion_pct": round(100 * vp / total_fraude, 2),
        "alertas_legitimas_pct": round(100 * fp / (vp + fp), 2) if vp + fp else None,
        "tasa_falsos_positivos_pct": round(100 * fp / (len(fraude) - total_fraude), 2),
    }


def preparar_evaluacion(csv):
    datos = pd.read_csv(csv)
    etiquetas = datos.set_index("id_transaccion", verify_integrity=True)["es_fraude"]
    transacciones = agregar_variables(datos.drop(columns=["es_fraude", "modalidad_fraude"]))
    reglas = aplicar_reglas(transacciones)
    fechas = transacciones["fecha_hora"].dt.normalize()
    dias = fechas.drop_duplicates().tolist()
    if len(dias) < 5:
        raise ValueError("Se requieren al menos cinco fechas distintas.")

    corte_validacion = dias[len(dias) * 6 // 10]
    corte_prueba = dias[len(dias) * 8 // 10]
    entrenamiento = fechas < corte_validacion
    validacion = (fechas >= corte_validacion) & (fechas < corte_prueba)
    prueba = fechas >= corte_prueba

    fraude = transacciones["id_transaccion"].map(etiquetas).to_numpy() == 1
    for particion in (entrenamiento, validacion, prueba):
        if np.unique(fraude[particion]).size != 2:
            raise ValueError("Cada particion debe contener operaciones legitimas y fraudulentas.")

    categoricas = ["tipo_operacion", "canal"]
    senales = pd.concat([transacciones[list(SENALES) + categoricas], reglas.astype(int)], axis=1)
    ajuste = pd.get_dummies(senales[entrenamiento], columns=categoricas)

    def preparar(particion):
        return pd.get_dummies(senales[particion], columns=categoricas).reindex(
            columns=ajuste.columns, fill_value=0
        )

    modelo = HistGradientBoostingClassifier(max_iter=100, random_state=42)
    modelo.fit(ajuste.to_numpy(dtype=np.float64), fraude[entrenamiento])

    alerta_base = reglas.any(axis=1).to_numpy()
    deteccion_base = alerta_base[validacion][fraude[validacion]].mean()
    fpr, deteccion, umbrales = roc_curve(
        fraude[validacion], modelo.predict_proba(preparar(validacion).to_numpy(dtype=np.float64))[:, 1],
        drop_intermediate=False,
    )
    elegibles = np.flatnonzero(np.isfinite(umbrales) & (deteccion >= deteccion_base))
    elegido = min(elegibles, key=lambda i: (fpr[i], -deteccion[i], -umbrales[i]))
    umbral = float(umbrales[elegido])

    fraude_prueba = fraude[prueba]
    base_prueba = alerta_base[prueba]
    candidato = modelo.predict_proba(preparar(prueba).to_numpy(dtype=np.float64))[:, 1] >= umbral
    resultado = {
        "validacion_desde": str(corte_validacion.date()),
        "prueba_desde": str(corte_prueba.date()),
        "umbral_elegido_en_validacion": umbral,
        "reglas_en_prueba": indicadores(fraude_prueba, base_prueba),
        "candidato_en_prueba": indicadores(fraude_prueba, candidato),
        "reglas_mas_revision_en_prueba": indicadores(fraude_prueba, base_prueba | candidato),
        "fraudes_en_prueba": {
            "detectados_por_ambos": int(np.count_nonzero(fraude_prueba & base_prueba & candidato)),
            "solo_reglas": int(np.count_nonzero(fraude_prueba & base_prueba & ~candidato)),
            "solo_candidato": int(np.count_nonzero(fraude_prueba & ~base_prueba & candidato)),
            "ninguno": int(np.count_nonzero(fraude_prueba & ~base_prueba & ~candidato)),
        },
    }

    # Solo se ofrecen observaciones para transacciones del tramo de prueba.
    ids_prueba = transacciones.loc[prueba, "id_transaccion"]
    matriz_prueba = preparar(prueba).to_numpy(dtype=np.float64)
    matriz_finita = bool(np.isfinite(matriz_prueba).all())
    posiciones_prueba = {identificador: i for i, identificador in enumerate(ids_prueba)}
    indices_reglas = [ajuste.columns.get_loc(regla) for regla in reglas.columns]

    columnas = {nombre: i for i, nombre in enumerate(ajuste.columns)}

    def observar(lote):
        ids = [
            tx["id_transaccion"] for tx in lote
            if tx["id_transaccion"] in posiciones_prueba
        ]
        if not ids:
            return lote

        posiciones = [posiciones_prueba[identificador] for identificador in ids]
        entradas = matriz_prueba[posiciones]
        por_id = {tx["id_transaccion"]: tx for tx in lote}
        for i, identificador in enumerate(ids):
            tx = por_id[identificador]
            if "n_salidas_60min" not in tx:
                continue
            salidas = tx["n_salidas_60min"]
            acumulado = tx["acumulado_dia_cop"]
            entradas[i, columnas["n_salidas_60min"]] = salidas
            entradas[i, columnas["acumulado_dia_cop"]] = acumulado
            entradas[i, columnas["R004"]] = salidas >= 4
            entradas[i, columnas["R010"]] = acumulado >= 1_500_000
        if matriz_finita:
            # Solo se sustituyen cuatro columnas por conteos y montos enteros del sandbox.
            with config_context(assume_finite=True):
                puntajes = modelo.predict_proba(entradas)[:, 1]
        else:
            puntajes = modelo.predict_proba(entradas)[:, 1]
        observaciones = {}
        for i, (identificador, puntaje) in enumerate(zip(ids, puntajes, strict=True)):
            regla_activa = bool(entradas[i, indices_reglas].any())
            revisar = bool(puntaje >= umbral and not regla_activa)
            observaciones[identificador] = {
                "modelo": "yuma-hgb-v1",
                "puntaje": float(puntaje),
                "recomendar_revision": revisar,
                "motivo": "puntaje_sobre_umbral_sin_alerta_de_reglas" if revisar else None,
            }

        return [
            {**tx, "observacion_riesgo": observaciones[tx["id_transaccion"]]}
            if tx["id_transaccion"] in observaciones else tx
            for tx in lote
        ]

    return resultado, observar


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "csv", nargs="?", type=Path,
        default=Path(__file__).with_name("transacciones.csv"),
    )
    args = parser.parse_args()

    resultado, _ = preparar_evaluacion(args.csv)
    print(json.dumps(resultado, indent=2))


if __name__ == "__main__":
    main()
