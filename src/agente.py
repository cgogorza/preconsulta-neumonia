"""El flujo de la preconsulta como grafo de LangGraph.

Paso 4a: cargar paciente → validar → predecir → buscar antecedentes.
Paso 4b (este): → resumir con el LLM → verificar (y, si falla, reintentar).
Paso 4c: se agregan las pausas (repreguntar al paciente y revisión del médico).

Ubicación en la escala de agencia (clase 6): es un WORKFLOW. Los pasos y su
orden los fija el código porque se conocen de antemano y, en un contexto
médico, importa que el recorrido sea predecible y fácil de auditar. Las
decisiones están en las aristas condicionales (por ejemplo, si hay un dato
inválido no se ejecuta el modelo) y, desde el paso 4b, en el LLM.
"""
import json
import operator
from pathlib import Path
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from src.historial import buscar_historial
from src.modelo import predecir
from src.resumen import generar_resumen
from src.validacion import validar_preconsulta
from src.verificacion import verificar

ROOT = Path(__file__).resolve().parents[1]


class Estado(TypedDict, total=False):
    """El estado compartido: cada nodo lee lo que necesita y agrega lo suyo."""
    patient_id: str
    paciente: dict      # datos fijos del paciente (nombre, edad, sexo)
    datos: dict         # lo que declaró en la preconsulta
    validacion: dict    # valores limpios, errores y faltantes
    prediccion: dict    # salida del clasificador
    historial: dict     # notas recuperadas y descartadas por el RAG
    resumen: dict       # salida estructurada del LLM
    verificacion: dict  # chequeos del resumen
    intentos: int       # cuántas veces se generó el resumen
    # Registro de cada intento: se ACUMULA (operator.add) en vez de pisarse.
    registro_verificaciones: Annotated[list, operator.add]
    estado_final: str   # cómo terminó el recorrido


def cargar_pacientes() -> dict:
    lista = json.loads((ROOT / "data" / "pacientes.json").read_text(encoding="utf-8"))
    return {p["patient_id"]: p for p in lista}


# ---------- Nodos ----------
def nodo_cargar(estado: Estado) -> Estado:
    paciente = cargar_pacientes()[estado["patient_id"]]
    datos = {**paciente["preconsulta"], **estado.get("datos", {})}  # lo que llegue en la entrada pisa al demo
    return {"paciente": {k: paciente[k] for k in ("patient_id", "nombre", "edad", "sexo")},
            "datos": datos}


def nodo_validar(estado: Estado) -> Estado:
    return {"validacion": validar_preconsulta(estado["datos"], estado["paciente"]["edad"])}


def nodo_predecir(estado: Estado) -> Estado:
    return {"prediccion": predecir(estado["validacion"]["valores"])}


def nodo_historial(estado: Estado) -> Estado:
    return {"historial": buscar_historial(estado["patient_id"], estado["datos"]["motivo"])}


MAX_INTENTOS = 2


def nodo_resumir(estado: Estado) -> Estado:
    # Si es un reintento, se le pasan al LLM los chequeos que fallaron.
    fallas = None
    if estado.get("verificacion"):
        fallas = [f"{c['nombre']}: {c['detalle']}"
                  for c in estado["verificacion"]["chequeos"] if not c["ok"]]
    return {"resumen": generar_resumen(estado, fallas),
            "intentos": estado.get("intentos", 0) + 1}


def nodo_verificar(estado: Estado) -> Estado:
    v = verificar(estado["resumen"], estado)
    final = "completo" if v["ok"] else (
        "verificacion_fallida" if estado["intentos"] >= MAX_INTENTOS else None)
    fallas = [c["nombre"] for c in v["chequeos"] if not c["ok"]]
    return {"verificacion": v, "registro_verificaciones": [{"intento": estado["intentos"], "fallas": fallas}],
            **({"estado_final": final} if final else {})}


def nodo_datos_invalidos(estado: Estado) -> Estado:
    # En el paso 4c, este nodo va a pausar el flujo para repreguntar al paciente.
    return {"estado_final": "requiere_repregunta"}


# ---------- Aristas condicionales ----------
def ruta_despues_de_validar(estado: Estado) -> str:
    # Decisión: con un dato inválido NO se ejecuta el modelo.
    return "datos_invalidos" if estado["validacion"]["errores"] else "predecir"


def ruta_despues_de_verificar(estado: Estado) -> str:
    # Patrón evaluador-optimizador (clase 6): si el resumen no pasa la
    # verificación, se reintenta una vez con las correcciones.
    if estado["verificacion"]["ok"] or estado["intentos"] >= MAX_INTENTOS:
        return "fin"
    return "resumir"


def construir_grafo():
    g = StateGraph(Estado)
    g.add_node("cargar", nodo_cargar)
    g.add_node("validar", nodo_validar)
    g.add_node("datos_invalidos", nodo_datos_invalidos)
    g.add_node("predecir", nodo_predecir)
    g.add_node("buscar_historial", nodo_historial)
    g.add_node("resumir", nodo_resumir)
    g.add_node("verificar", nodo_verificar)

    g.add_edge(START, "cargar")
    g.add_edge("cargar", "validar")
    g.add_conditional_edges("validar", ruta_despues_de_validar,
                            ["datos_invalidos", "predecir"])
    g.add_edge("datos_invalidos", END)
    g.add_edge("predecir", "buscar_historial")
    g.add_edge("buscar_historial", "resumir")
    g.add_edge("resumir", "verificar")
    g.add_conditional_edges("verificar", ruta_despues_de_verificar,
                            {"resumir": "resumir", "fin": END})
    return g.compile()
