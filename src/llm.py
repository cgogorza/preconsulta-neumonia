"""Conexión con el LLM (Groq).

La clave se lee del archivo .env, que NO se sube al repositorio.
Ver .env.example para el formato.
"""
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

MODELO_LLM = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")  # el de la clase 2


@lru_cache
def llm():
    if not os.getenv("GROQ_API_KEY"):
        raise RuntimeError("Falta GROQ_API_KEY. Creá el archivo .env en la raíz del proyecto "
                           "con la línea GROQ_API_KEY=gsk_... (ver .env.example).")
    from langchain_groq import ChatGroq
    # Temperatura 0: queremos el resumen más estable posible entre corridas.
    # max_retries alto: el plan gratuito de Groq limita los pedidos por minuto.
    return ChatGroq(model=MODELO_LLM, temperature=0, max_retries=6)
