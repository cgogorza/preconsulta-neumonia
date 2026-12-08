"""Extensión · Errores por subgrupo, fairness e importancia global de las variables.

Sobre el conjunto de TEST (data/test.csv, el que no se usó para entrenar):
  - MetricFrame de fairlearn (clase 4) por sexo y por grupo de edad:
    sensibilidad (TPR), tasa de falsos negativos, tasa de falsos positivos,
    VPP, tasa de alertas y calibración (probabilidad media vs. prevalencia).
  - Diferencia máxima entre grupos de la sensibilidad (equal opportunity):
    en una preconsulta, el error caro es no detectar una neumonía.
  - Importancia global: promedio del |aporte SHAP| de cada variable.

Uso:  python scripts/analizar_fairness.py
Sale: models/fairness.json (lo usa la pantalla Explicabilidad de la app)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from fairlearn.metrics import MetricFrame, false_negative_rate, false_positive_rate, selection_rate
from sklearn.metrics import confusion_matrix, precision_score, recall_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.explicacion import ETIQUETAS, shap_valores  # noqa: E402
from src.modelo import _cargar  # noqa: E402

GRUPOS_EDAD = {"Menos de 40": (0, 39), "40 a 64": (40, 64), "65 o más": (65, 200)}


def grupo_edad(e: int) -> str:
    return next(g for g, (lo, hi) in GRUPOS_EDAD.items() if lo <= e <= hi)


def matriz(y, pred) -> dict:
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {"tp": int(tp), "fn": int(fn), "fp": int(fp), "tn": int(tn)}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    modelo, m = _cargar()
    test = pd.read_csv(ROOT / "data" / "test.csv")
    X, y = test[m["features"]], test["neumonia"]
    p = modelo.predict_proba(X)[:, 1]
    pred = (p >= m["umbral"]).astype(int)
    sensibles = {"sexo": test["sexo"].map({"F": "Femenino", "M": "Masculino"}).rename("sexo"),
                 "grupo_edad": test["edad"].map(grupo_edad).rename("grupo_edad")}

    metricas = {
        "n": lambda yt, yp: len(yt),
        "prevalencia": lambda yt, yp: float(np.mean(yt)),
        "sensibilidad": recall_score,
        "falsos_negativos": false_negative_rate,
        "falsos_positivos": false_positive_rate,
        "vpp": lambda yt, yp: precision_score(yt, yp, zero_division=0),
        "tasa_alertas": selection_rate,
    }
    salida = {"umbral": m["umbral"], "n_test": len(test), "por_atributo": {}}
    for atributo, s in sensibles.items():
        mf = MetricFrame(metrics=metricas, y_true=y, y_pred=pred, sensitive_features=s)
        tabla = mf.by_group.reset_index().rename(columns={atributo: "grupo"})
        filas = []
        for _, f in tabla.iterrows():
            mask = (s == f["grupo"]).values
            filas.append({
                "grupo": f["grupo"], "n": int(f["n"]),
                **{k: round(float(f[k]), 3) for k in metricas if k != "n"},
                "probabilidad_media": round(float(p[mask].mean()), 3),
                "matriz": matriz(y[mask], pred[mask]),
            })
        if atributo == "grupo_edad":
            filas.sort(key=lambda x: list(GRUPOS_EDAD).index(x["grupo"]))
        dif = mf.difference()
        salida["por_atributo"][atributo] = {
            "grupos": filas,
            "diferencia_sensibilidad": round(float(dif["sensibilidad"]), 3),
            "diferencia_falsos_positivos": round(float(dif["falsos_positivos"]), 3),
            "diferencia_tasa_alertas": round(float(dif["tasa_alertas"]), 3),
        }
    salida["total"] = {"sensibilidad": round(float(recall_score(y, pred)), 3),
                       "falsos_positivos": round(float(false_positive_rate(y, pred)), 3),
                       "matriz": matriz(y, pred)}

    # Importancia global: promedio del |aporte SHAP| en el test.
    contrib = shap_valores(X)[:, :-1]
    imp = sorted(zip(m["features"], np.abs(contrib).mean(axis=0)), key=lambda x: -x[1])
    salida["importancia_global"] = [{"feature": f, "etiqueta": ETIQUETAS[f][0], "media_abs_shap": round(float(v), 3)}
                                    for f, v in imp]

    (ROOT / "models" / "fairness.json").write_text(json.dumps(salida, ensure_ascii=False, indent=2),
                                                   encoding="utf-8", newline="\n")
    for atributo, d in salida["por_atributo"].items():
        print(f"\n{atributo}  (diferencia de sensibilidad entre grupos: {d['diferencia_sensibilidad']})")
        print(f"  {'grupo':12s} {'n':>4s} {'prev':>5s} {'sens':>5s} {'FN':>5s} {'FP':>5s} {'VPP':>5s} {'alertas':>7s} {'p media':>7s}")
        for g in d["grupos"]:
            print(f"  {g['grupo']:12s} {g['n']:4d} {g['prevalencia']:5.2f} {g['sensibilidad']:5.2f} "
                  f"{g['falsos_negativos']:5.2f} {g['falsos_positivos']:5.2f} {g['vpp']:5.2f} "
                  f"{g['tasa_alertas']:7.2f} {g['probabilidad_media']:7.2f}")
    print("\nImportancia global (media |SHAP|):",
          ", ".join(f"{i['etiqueta']} {i['media_abs_shap']}" for i in salida["importancia_global"]))
    print("\nGuardado en models/fairness.json")


if __name__ == "__main__":
    main()
