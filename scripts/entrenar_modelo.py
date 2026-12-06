"""Paso 2 · Entrena el clasificador de neumonía y lo evalúa sobre el test.

Pasos:
  1. Separar train y test ANTES de todo (evita data leakage, clase 1).
  2. Baseline simple: regresión logística.
  3. XGBoost con búsqueda de hiperparámetros por validación cruzada.
  4. Elegir el umbral con datos de train (nunca con el test).
  5. Evaluar en el test: AUROC, sensibilidad, especificidad, VPP y calibración.
  6. Guardar el modelo y sus métricas.

Uso:  python scripts/entrenar_modelo.py
Sale: models/modelo_xgb.json, models/metricas.json, data/test.csv
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.calibration import calibration_curve
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, confusion_matrix, roc_auc_score
from sklearn.model_selection import (RandomizedSearchCV, StratifiedKFold,
                                     cross_val_predict, train_test_split)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "consultas_sinteticas.csv"
SEED = 42

# Variables disponibles antes de la consulta. El sexo NO se usa como variable:
# no aporta clínicamente y lo reservamos para evaluar fairness (clase 4).
FEATURES = [
    "edad",      # edad en años
    "temp",      # temperatura corporal en °C (última medición en casa)
    "spo2",      # saturación de oxígeno en % (oxímetro de dedo, en reposo)
    "fr",        # frecuencia respiratoria: respiraciones por minuto
    "fc",        # frecuencia cardíaca: latidos por minuto (pulso)
    "tos_prod",  # tos productiva, con flema (1 = sí, 0 = no)
    "disnea",    # disnea: falta de aire (1 = sí, 0 = no)
    "pleur",     # dolor pleurítico: dolor en el pecho al respirar hondo (1 = sí, 0 = no)
    "epoc",      # tiene EPOC, enfermedad pulmonar obstructiva crónica (1 = sí, 0 = no)
]
# Las mismas descripciones se guardan en models/metricas.json, porque JSON no admite comentarios.
DESCRIPCION_FEATURES = {
    "edad": "Edad en años",
    "temp": "Temperatura corporal en °C (última medición en casa)",
    "spo2": "Saturación de oxígeno en % (oxímetro de dedo, en reposo)",
    "fr": "Frecuencia respiratoria: respiraciones por minuto",
    "fc": "Frecuencia cardíaca: latidos por minuto (pulso)",
    "tos_prod": "Tos productiva, con flema (1 = sí, 0 = no)",
    "disnea": "Disnea: falta de aire (1 = sí, 0 = no)",
    "pleur": "Dolor pleurítico: dolor en el pecho al respirar hondo (1 = sí, 0 = no)",
    "epoc": "Tiene EPOC, enfermedad pulmonar obstructiva crónica (1 = sí, 0 = no)",
}
TARGET = "neumonia"
SENSIBILIDAD_OBJETIVO = 0.85  # en una preconsulta, perder una neumonía es el error caro


def metricas(y, p, umbral):
    pred = (p >= umbral).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred).ravel()
    return {
        "auroc": round(roc_auc_score(y, p), 3),
        "sensibilidad": round(tp / (tp + fn), 3),
        "especificidad": round(tn / (tn + fp), 3),
        "vpp": round(tp / (tp + fp), 3),
        "brier": round(brier_score_loss(y, p), 3),
        "matriz": {"tp": int(tp), "fn": int(fn), "fp": int(fp), "tn": int(tn)},
    }


def main():
    df = pd.read_csv(DATA)
    X, y = df[FEATURES], df[TARGET]

    # 1. Split estratificado: el test queda guardado y no se toca hasta el final.
    X_tr, X_te, y_tr, y_te, idx_tr, idx_te = train_test_split(
        X, y, df.index, test_size=0.2, stratify=y, random_state=SEED)
    cv = StratifiedKFold(5, shuffle=True, random_state=SEED)

    # 2. Baseline: la imputación y el escalado viven DENTRO del Pipeline,
    #    así se ajustan solo con los datos de cada fold.
    baseline = Pipeline([
        ("imputar", SimpleImputer(strategy="median")),
        ("escalar", StandardScaler()),
        ("clf", LogisticRegression(max_iter=1000)),
    ])
    baseline.fit(X_tr, y_tr)

    # 3. XGBoost maneja los faltantes solo: aprende hacia qué rama mandarlos.
    busqueda = RandomizedSearchCV(
        XGBClassifier(eval_metric="logloss", random_state=SEED, n_jobs=1),
        {
            "n_estimators": [100, 200, 300, 500],
            "max_depth": [2, 3, 4, 5],
            "learning_rate": [0.02, 0.05, 0.1],
            "subsample": [0.8, 1.0],
            "min_child_weight": [1, 5, 10],
        },
        n_iter=20, scoring="roc_auc", cv=cv, random_state=SEED, n_jobs=-1,
    )
    busqueda.fit(X_tr, y_tr)
    modelo = busqueda.best_estimator_

    # 4. Umbral: con predicciones out-of-fold sobre TRAIN, el más alto que
    #    todavía alcanza la sensibilidad objetivo.
    p_oof = cross_val_predict(modelo, X_tr, y_tr, cv=cv, method="predict_proba")[:, 1]
    umbrales = np.arange(0.05, 0.95, 0.01)
    sens = [((p_oof >= u) & (y_tr == 1)).sum() / (y_tr == 1).sum() for u in umbrales]
    umbral = float(round(max(u for u, s in zip(umbrales, sens) if s >= SENSIBILIDAD_OBJETIVO), 2))

    # 5. Evaluación final, una sola vez, sobre el test.
    p_te = modelo.predict_proba(X_te)[:, 1]
    p_base = baseline.predict_proba(X_te)[:, 1]
    res = metricas(y_te, p_te, umbral)
    frac_real, p_media = calibration_curve(y_te, p_te, n_bins=5, strategy="quantile")

    info = {
        "modelo": "XGBoost",
        "hiperparametros": busqueda.best_params_,
        "dataset": "data/consultas_sinteticas.csv (sintético, generado con scripts/generar_datos.py)",
        "objetivo": "neumonía confirmada por radiografía dentro de las 72 h",
        "features": FEATURES,
        "descripcion_features": DESCRIPCION_FEATURES,
        "n_train": len(X_tr), "n_test": len(X_te),
        "prevalencia_test": round(y_te.mean(), 3),
        "umbral": umbral,
        "criterio_umbral": f"el más alto con sensibilidad >= {SENSIBILIDAD_OBJETIVO} en train (out-of-fold)",
        "auroc_cv_train": round(busqueda.best_score_, 3),
        "test": res,
        "baseline_logistica_auroc_test": round(roc_auc_score(y_te, p_base), 3),
        "calibracion_test": [{"p_predicha": round(a, 2), "frecuencia_real": round(b, 2)}
                             for a, b in zip(p_media, frac_real)],
    }

    # 6. Guardar.
    (ROOT / "models").mkdir(exist_ok=True)
    # Formato propio de XGBoost (JSON): se lee igual en Windows, Mac y Linux.
    # Pickle/joblib no es portable entre computadoras ni versiones.
    modelo.save_model(ROOT / "models" / "modelo_xgb.json")
    (ROOT / "models" / "metricas.json").write_text(
        json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n")
    # El test (con sexo y edad) se guarda para el análisis de fairness y SHAP.
    df.loc[idx_te].to_csv(ROOT / "data" / "test.csv", index=False)

    print(f"AUROC  baseline {info['baseline_logistica_auroc_test']}  ·  XGBoost {res['auroc']}")
    print(f"Umbral {umbral}  ·  sensibilidad {res['sensibilidad']}  ·  especificidad "
          f"{res['especificidad']}  ·  VPP {res['vpp']}  ·  Brier {res['brier']}")
    print("Matriz de confusión:", res["matriz"])
    print("Calibración (predicha -> real):",
          ", ".join(f"{c['p_predicha']}->{c['frecuencia_real']}" for c in info["calibracion_test"]))


if __name__ == "__main__":
    main()
