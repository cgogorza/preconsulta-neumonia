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


def invocar_estructurado(modelo_chat, esquema, mensajes, intentos: int = 3):
    """Pide una salida estructurada (Pydantic) de forma robusta.

    - method="json_schema" con strict=True: Groq restringe la generación para
      que el JSON respete el esquema (evita JSON mal cerrado, que pasó con el
      modo por "tool calling": hallazgo 14).
    - Si igual falla (límite de pedidos, error del servidor), reintenta.
    """
    ultimo_error = None
    for _ in range(intentos):
        try:
            return modelo_chat.with_structured_output(
                esquema, method="json_schema", strict=True).invoke(mensajes)
        except Exception as e:  # noqa: BLE001
            ultimo_error = e
    # Plan B: a veces el modo estricto falla siempre con la misma entrada
    # (json_validate_failed, hallazgo 21). Se intenta una vez por "tool calling".
    try:
        return modelo_chat.with_structured_output(esquema).invoke(mensajes)
    except Exception:  # noqa: BLE001
        raise ultimo_error from None
