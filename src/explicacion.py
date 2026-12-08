"""Extensión · Explicar una predicción individual con valores SHAP.

Se usa TreeSHAP, el algoritmo exacto para árboles (clase 4), calculado por el
propio XGBoost (pred_contribs=True). Da el mismo resultado que la librería
shap con TreeExplainer, sin agregar esa dependencia (que requiere numba y
suele fallar con versiones nuevas de Python en Windows).

Los aportes están en log-odds (la escala interna del modelo):
    log-odds de la predicción = valor base + suma de los aportes
    probabilidad = 1 / (1 + e^(−log-odds))
Un aporte positivo sube la probabilidad de neumonía; uno negativo la baja.
"""
import math

import numpy as np
import pandas as pd
import xgboost as xgb

from src.modelo import _cargar

ETIQUETAS = {
    "edad": ("Edad", "años"), "temp": ("Temperatura", "°C"), "spo2": ("Saturación (SpO₂)", "%"),
    "fr": ("Frecuencia respiratoria", "rpm"), "fc": ("Frecuencia cardíaca", "lpm"),
    "tos_prod": ("Tos con flema", None), "disnea": ("Falta de aire", None),
    "pleur": ("Dolor al respirar", None), "epoc": ("EPOC", None),
}


def sigmoide(z: float) -> float:
    return 1 / (1 + math.exp(-z))


def valor_texto(feature: str, valor) -> str:
    if valor is None or (isinstance(valor, float) and math.isnan(valor)):
        return "sin dato"
    _, unidad = ETIQUETAS[feature]
    if unidad is None:
        return "sí" if valor else "no"
    return f"{valor:g} {unidad}".replace(".", ",")


def shap_valores(X: pd.DataFrame) -> np.ndarray:
    """Matriz de aportes SHAP: una fila por paciente, una columna por variable + el valor base al final."""
    modelo, _ = _cargar()
    return modelo.get_booster().predict(xgb.DMatrix(X), pred_contribs=True)


def explicar(valores: dict) -> dict:
    """Explica la predicción de un paciente (valores validados, None = faltante)."""
    _, metricas = _cargar()
    features = metricas["features"]
    X = pd.DataFrame([[np.nan if valores.get(f) is None else valores[f] for f in features]],
                     columns=features, dtype=float)
    fila = shap_valores(X)[0]
    base, aportes = float(fila[-1]), fila[:-1]
    logodds = base + float(aportes.sum())
    filas = [{"feature": f, "etiqueta": ETIQUETAS[f][0], "valor": valor_texto(f, valores.get(f)),
              "faltante": valores.get(f) is None, "aporte": round(float(a), 3)}
             for f, a in zip(features, aportes)]
    filas.sort(key=lambda x: abs(x["aporte"]), reverse=True)
    return {"base_logodds": round(base, 3), "base_probabilidad": round(sigmoide(base), 3),
            "logodds": round(logodds, 3), "probabilidad": round(sigmoide(logodds), 3),
            "aportes": filas}
