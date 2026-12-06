"""Paso 1 · Genera el dataset sintético de consultas ambulatorias.

Cada fila es una consulta de un adulto por tos o fiebre. La variable objetivo
`neumonia` indica si se confirmó neumonía por radiografía dentro de las 72 h.

Solo se usan variables que se conocen ANTES de la consulta (lo que el paciente
puede declarar o medir en casa). La radiografía no es un feature: es lo que
define el objetivo, y usarla sería target leakage (clase 1).

Uso:  python scripts/generar_datos.py
Sale: data/consultas_sinteticas.csv
"""
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
N = 4812
OUT = Path(__file__).resolve().parents[1] / "data" / "consultas_sinteticas.csv"


def generar(n: int = N, seed: int = SEED) -> pd.DataFrame:
    rng = np.random.default_rng(seed)

    # --- 1. Datos demográficos y antecedentes -------------------------------
    edad = np.clip(rng.normal(52, 18, n), 18, 95).round().astype(int)
    sexo = rng.choice(["F", "M"], size=n)
    # La EPOC es más frecuente a mayor edad.
    epoc = rng.random(n) < (0.02 + 0.0025 * (edad - 18))

    # --- 2. Variable objetivo -----------------------------------------------
    # El riesgo base sube con la edad y con la EPOC.
    logit = -1.05 + 0.025 * (edad - 52) + 0.9 * epoc + rng.normal(0, 0.3, n)
    neumonia = rng.random(n) < 1 / (1 + np.exp(-logit))

    # --- 3. Síntomas y signos, según tenga o no neumonía ---------------------
    # Supuesto documentado: en menores de 40 la neumonía suele presentarse de
    # forma más leve ("atípica"), así que sus signos se parecen más a los de un
    # cuadro sin neumonía. Esto vuelve más difícil detectarla en ese grupo.
    leve = neumonia & (edad < 40)
    k = np.where(leve, 0.45, 1.0)  # fracción del efecto de la neumonía

    def signo(base, efecto, sd):
        return base + k * efecto * neumonia + rng.normal(0, sd, n)

    temp = np.clip(signo(37.5, 0.7, 0.75), 35.5, 41.0).round(1)
    spo2 = np.clip(signo(96.4, -2.4, 2.3) - 1.8 * epoc - 0.02 * (edad - 52), 78, 100).round()
    fr = np.clip(signo(17, 3.2, 3.5), 10, 44).round()
    fc = np.clip(signo(84, 8, 13), 50, 150).round()

    def sintoma(p_no, p_si):
        p = p_no + k * (p_si - p_no) * neumonia
        return rng.random(n) < p

    tos_prod = sintoma(0.32, 0.60)
    disnea = sintoma(0.20, 0.45) | (epoc & (rng.random(n) < 0.25))
    pleur = sintoma(0.08, 0.26)

    df = pd.DataFrame({
        "edad": edad, "sexo": sexo,
        "temp": temp, "spo2": spo2, "fr": fr, "fc": fc,
        "tos_prod": tos_prod.astype(int), "disnea": disnea.astype(int),
        "pleur": pleur.astype(int), "epoc": epoc.astype(int),
        "neumonia": neumonia.astype(int),
    })

    # --- 4. Datos faltantes, como en la vida real ----------------------------
    # No todos tienen oxímetro ni saben contar el pulso o las respiraciones.
    for col, p in {"spo2": 0.06, "fr": 0.10, "fc": 0.12}.items():
        df.loc[rng.random(n) < p, col] = np.nan

    df.insert(0, "consulta_id", [f"C-{i:05d}" for i in range(1, n + 1)])
    return df


if __name__ == "__main__":
    df = generar()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)
    print(f"Guardado {OUT.name}: {len(df)} consultas")
    print(f"Prevalencia de neumonía: {df.neumonia.mean():.1%}")
