"""El clasificador de neumonía entrenado en el paso 2, listo para usar."""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parents[1]


@lru_cache
def _cargar():
    metricas = json.loads((ROOT / "models" / "metricas.json").read_text(encoding="utf-8"))
    modelo = XGBClassifier()
    modelo.load_model(ROOT / "models" / "modelo_xgb.json")
    return modelo, metricas


def predecir(valores: dict) -> dict:
    """Recibe los valores validados (None = faltante) y devuelve la predicción."""
    modelo, metricas = _cargar()
    features, umbral = metricas["features"], metricas["umbral"]
    fila = pd.DataFrame([[np.nan if valores.get(f) is None else valores[f] for f in features]],
                        columns=features, dtype=float)
    p = float(modelo.predict_proba(fila)[0, 1])
    # Texto con coma decimal, que es el que tiene que aparecer en el resumen.
    if p >= 0.995:
        texto = "mayor a 0,99"
    elif p < 0.005:
        texto = "menor a 0,01"
    else:
        texto = f"{p:.2f}".replace(".", ",")
    return {
        "probabilidad": round(p, 3),
        "probabilidad_texto": texto,
        "umbral": umbral,
        "sobre_umbral": p >= umbral,
        "variables_faltantes": [f for f in features if valores.get(f) is None],
        "modelo": f"{metricas['modelo']} · AUROC en test {metricas['test']['auroc']}",
    }
