"""El clasificador de neumonía entrenado en el paso 2, listo para usar."""
import json
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


@lru_cache
def _cargar():
    paquete = joblib.load(ROOT / "models" / "modelo.joblib")
    metricas = json.loads((ROOT / "models" / "metricas.json").read_text(encoding="utf-8"))
    return paquete, metricas


def predecir(valores: dict) -> dict:
    """Recibe los valores validados (None = faltante) y devuelve la predicción."""
    paquete, metricas = _cargar()
    features, umbral = paquete["features"], paquete["umbral"]
    fila = pd.DataFrame([[np.nan if valores.get(f) is None else valores[f] for f in features]],
                        columns=features, dtype=float)
    p = float(paquete["modelo"].predict_proba(fila)[0, 1])
    return {
        "probabilidad": round(p, 2),
        "umbral": umbral,
        "sobre_umbral": p >= umbral,
        "variables_faltantes": [f for f in features if valores.get(f) is None],
        "modelo": f"{metricas['modelo']} · AUROC en test {metricas['test']['auroc']}",
    }
