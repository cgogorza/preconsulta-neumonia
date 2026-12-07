"""El flujo de la preconsulta como grafo de LangGraph.

Paso 4a: cargar paciente → validar → predecir → buscar antecedentes.
Paso 4b: → resumir con el LLM → verificar (y, si falla, reintentar).
Paso 4c (este): pausas con intervención humana (human-in-the-loop, clase 6):
  - si un dato es inválido, el flujo se PAUSA, le repregunta al paciente y,
    con la respuesta, vuelve a validar;
  - al final, el flujo se PAUSA para que el médico revise el resumen.

Para poder pausar y retomar, el grafo usa un checkpointer: guarda el estado
en cada paso, identificado por un thread_id (uno por preconsulta).

Ubicación en la escala de agencia (clase 6): es un WORKFLOW. Los pasos y su
orden los fija el código porque se conocen de antemano y, en un contexto
médico, importa que el recorrido sea predecible y fácil de auditar. Las
decisiones están en las aristas condicionales (si hay un dato inválido no se
ejecuta el modelo; si el resumen no pasa la verificación, se reintenta) y en
el LLM (qué notas son pertinentes y cómo redactar el resumen). Las decisiones
finales quedan en manos de personas: el paciente confirma sus datos y el
médico revisa el resumen.
"""
import json
import operator
from pathlib import Path
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from src.historial import buscar_historial
from src.modelo import predecir
from src.resumen import generar_resumen
from src.validacion import validar_preconsulta
from src.verificacion import verificar

ROOT = Path(__file__).resolve().parents[1]

MAX_INTENTOS = 2       # generaciones del resumen (1 + 1 reintento)
MAX_REPREGUNTAS = 2    # veces que se repregunta un mismo dato antes de darlo por faltante

DECISIONES_MEDICO = {
    "revisado": "Revisado por el profesional",
    "editar": "El profesional va a editar el resumen",
    "prediccion_incorrecta": "Predicción marcada como incorrecta",
}


class Estado(TypedDict, total=False):
    """El estado compartido: cada nodo lee lo que necesita y agrega lo suyo."""
    patient_id: str
    paciente: dict      # datos fijos del paciente (nombre, edad, sexo)
    datos: dict         # lo que declaró en la preconsulta
    validacion: dict    # valores limpios, errores y faltantes
    repreguntas: dict   # cuántas veces se repreguntó cada campo
    prediccion: dict    # salida del clasificador
    historial: dict     # notas recuperadas y descartadas por el RAG
    resumen: dict       # salida estructurada del LLM
    verificacion: dict  # chequeos del resumen
    intentos: int       # cuántas veces se generó el resumen
    revision: dict      # decisión del médico
    estado_final: str   # cómo terminó la parte automática
    # Registros que se ACUMULAN (operator.add) en vez de pisarse:
    registro_repreguntas: Annotated[list, operator.add]
    registro_verificaciones: Annotated[list, operator.add]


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


def nodo_repreguntar(estado: Estado) -> Estado:
    """Pausa el flujo y le vuelve a preguntar al paciente el primer dato inválido.

    Ojo: al retomar, LangGraph vuelve a ejecutar este nodo desde el principio
    y `interrupt` devuelve la respuesta. Por eso no hay nada con efectos
    secundarios antes del `interrupt`.
    """
    error = estado["validacion"]["errores"][0]
    campo = error["campo"]
    veces = estado.get("repreguntas", {}).get(campo, 0)
    datos = dict(estado["datos"])

    if veces >= MAX_REPREGUNTAS:
        # No insistir para siempre: el dato queda como faltante y el médico lo confirma.
        datos[campo] = ""
        return {"datos": datos, "registro_repreguntas": [
            {"campo": campo, "respuesta": None,
             "resultado": f"se marca como faltante tras {MAX_REPREGUNTAS} repreguntas"}]}

    sugerencia = error.get("sugerencia")
    if sugerencia is not None:
        pregunta = f"{error['mensaje']} ¿Quisiste decir {str(sugerencia).replace('.', ',')}? (sí / otro valor / no sé)"
    else:
        pregunta = f"{error['mensaje']} ¿Podés volver a ingresarlo? Si no lo sabés, respondé «no sé»."

    respuesta = str(interrupt({"tipo": "repregunta", "campo": campo,
                               "pregunta": pregunta, "sugerencia": sugerencia})).strip()

    nuevo = str(sugerencia) if sugerencia is not None and respuesta.lower() in {"sí", "si", "s"} else respuesta
    datos[campo] = nuevo
    return {"datos": datos,
            "repreguntas": {**estado.get("repreguntas", {}), campo: veces + 1},
            "registro_repreguntas": [{"campo": campo, "valor_original": error["valor"],
                                      "respuesta": respuesta, "nuevo_valor": nuevo}]}


def nodo_predecir(estado: Estado) -> Estado:
    return {"prediccion": predecir(estado["validacion"]["valores"])}


def nodo_historial(estado: Estado) -> Estado:
    return {"historial": buscar_historial(estado["patient_id"], estado["datos"]["motivo"])}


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


def nodo_revision_medico(estado: Estado) -> Estado:
    """Pausa el flujo hasta que el médico revise el resumen.

    El resumen nunca se da por bueno solo: aunque pase la verificación, la
    decisión final es del profesional. Si la verificación falló, se le avisa.
    """
    respuesta = interrupt({
        "tipo": "revision",
        "aviso": None if estado["verificacion"]["ok"]
                 else "El resumen NO pasó la verificación automática: revisalo con cuidado.",
        "opciones": DECISIONES_MEDICO,
    })
    if isinstance(respuesta, str):
        respuesta = {"decision": respuesta}
    decision = respuesta.get("decision")
    if decision not in DECISIONES_MEDICO:
        raise ValueError(f"Decisión inválida: {decision}. Opciones: {list(DECISIONES_MEDICO)}")
    return {"revision": {"decision": decision, "descripcion": DECISIONES_MEDICO[decision],
                         "comentario": respuesta.get("comentario", "")}}


# ---------- Aristas condicionales ----------
def ruta_despues_de_validar(estado: Estado) -> str:
    # Decisión: con un dato inválido NO se ejecuta el modelo; se repregunta.
    return "repreguntar" if estado["validacion"]["errores"] else "predecir"


def ruta_despues_de_verificar(estado: Estado) -> str:
    # Patrón evaluador-optimizador (clase 6): si el resumen no pasa la
    # verificación, se reintenta una vez con las correcciones.
    if estado["verificacion"]["ok"] or estado["intentos"] >= MAX_INTENTOS:
        return "revision_medico"
    return "resumir"


def construir_grafo(checkpointer=None):
    g = StateGraph(Estado)
    g.add_node("cargar", nodo_cargar)
    g.add_node("validar", nodo_validar)
    g.add_node("repreguntar", nodo_repreguntar)
    g.add_node("predecir", nodo_predecir)
    g.add_node("buscar_historial", nodo_historial)
    g.add_node("resumir", nodo_resumir)
    g.add_node("verificar", nodo_verificar)
    g.add_node("revision_medico", nodo_revision_medico)

    g.add_edge(START, "cargar")
    g.add_edge("cargar", "validar")
    g.add_conditional_edges("validar", ruta_despues_de_validar, ["repreguntar", "predecir"])
    g.add_edge("repreguntar", "validar")          # con la respuesta, se vuelve a validar
    g.add_edge("predecir", "buscar_historial")
    g.add_edge("buscar_historial", "resumir")
    g.add_edge("resumir", "verificar")
    g.add_conditional_edges("verificar", ruta_despues_de_verificar, ["resumir", "revision_medico"])
    g.add_edge("revision_medico", END)
    # El checkpointer guarda el estado para poder pausar y retomar.
    # InMemorySaver lo guarda en memoria: alcanza para el script y para Streamlit.
    return g.compile(checkpointer=checkpointer or InMemorySaver())
