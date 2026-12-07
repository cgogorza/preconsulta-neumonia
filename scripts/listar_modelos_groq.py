"""Lista los modelos de Groq que tu cuenta puede usar (lee la clave del .env).

Uso:  python scripts/listar_modelos_groq.py
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import src.llm  # noqa: E402,F401  (carga el .env)
from groq import Groq  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
modelos = Groq(api_key=os.environ["GROQ_API_KEY"]).models.list().data
for m in sorted(modelos, key=lambda m: m.id):
    print(f"{m.id:45s} {m.owned_by}")
