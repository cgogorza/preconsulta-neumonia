"""Corre el flujo de la preconsulta para un paciente y muestra cada paso.

El flujo se PAUSA en dos momentos y el script te pregunta en la terminal:
  - si un dato del paciente es inválido (repregunta al paciente),
  - al final, para la revisión del médico.

Uso:
  python scripts/correr_caso.py P-0217
  python scripts/correr_caso.py P-0388                      (repregunta la temperatura)
  python scripts/correr_caso.py --todos --auto              (responde solo: acepta la sugerencia
                                                             o «no sé», y marca «revisado»)
  python scripts/correr_caso.py P-0388 --dato temp=37.6     (cambia un dato de entrada)
  python scripts/correr_caso.py --grafo                     (dibuja el grafo en Mermaid)
"""
import argparse
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from langgraph.types import Command  # noqa: E402

from src.agente import DECISIONES_MEDICO, cargar_pacientes, construir_grafo  # noqa: E402

SALIDAS = ROOT / "salidas"


def mostrar_resumen(r: dict):
    p = r["paciente"]
    print(f"\n=== {p['nombre']} ({p['patient_id']}) · {p['edad']} años · {p['sexo']} ===")
    print(f"Motivo: {r['datos']['motivo']}")
    for reg in r.get("registro_repreguntas", []):
        if "resultado" in reg:
            print(f"  [REPREGUNTA] {reg['campo']}: {reg['resultado']}")
        else:
            print(f"  [REPREGUNTA] {reg['campo']}: «{reg['valor_original']}» → «{reg['nuevo_valor']}»")
    if r["validacion"]["faltantes"]:
        print("  [FALTA] " + ", ".join(f["etiqueta"] for f in r["validacion"]["faltantes"]))

    m = r["prediccion"]
    print(f"Clasificador: probabilidad {m['probabilidad_texto']} "
          f"({'por encima' if m['sobre_umbral'] else 'por debajo'} del umbral {m['umbral']})")

    h = r["historial"]
    print(f"Historial: {len(h['recuperadas'])} de {h['indexadas']} notas superan el umbral {h['umbral']}")
    for n in h["recuperadas"]:
        print(f"  {n['score']:.3f}  {n['note_id']} · {n['fecha']} · {n['tipo']}")
    if not h["evidencia_suficiente"]:
        print("  Sin notas que superen el umbral.")

    res = r["resumen"]
    for d in res["notas_descartadas"]:
        print(f"  El LLM descartó {d['note_id']}: {d['motivo']}")
    print(f"\n--- Resumen para revisión (intento {r['intentos']}) ---")
    for o in res["oraciones"]:
        inf = " [inferencia]" if o["inferencia"] else ""
        print(f"• {o['texto']}  [{', '.join(o['fuentes'])}]{inf}")
    print("Falta confirmar:")
    for f in res["falta_confirmar"]:
        print(f"  - {f}")

    for reg in r["registro_verificaciones"]:
        if reg["fallas"]:
            print(f"\n[Intento {reg['intento']} rechazado por la verificación: {'; '.join(reg['fallas'])}]")
    print("\n--- Verificación ---")
    for c in r["verificacion"]["chequeos"]:
        print(f"  {'OK   ' if c['ok'] else 'FALLA'} {c['nombre']}" + (f" · {c['detalle']}" if c["detalle"] else ""))
    print(f"Estado: {r['estado_final']}")


def responder(pedido: dict, auto: bool):
    """Muestra lo que pide el flujo pausado y devuelve la respuesta."""
    if pedido["tipo"] == "repregunta":
        print(f"\n[PAUSA · repregunta al paciente] {pedido['pregunta']}")
        if auto:
            r = "sí" if pedido["sugerencia"] is not None else "no sé"
            print(f"> {r}   (respuesta automática)")
            return r
        return input("> ")

    # Revisión del médico
    print("\n[PAUSA · revisión del médico]")
    if pedido["aviso"]:
        print(f"  ATENCIÓN: {pedido['aviso']}")
    opciones = list(pedido["opciones"])
    for i, (k, desc) in enumerate(pedido["opciones"].items(), 1):
        print(f"  {i}. {desc}")
    if auto:
        print("> 1   (respuesta automática)")
        return {"decision": "revisado", "comentario": "respuesta automática del script"}
    while True:
        elegida = input("> Elegí una opción (1-3): ").strip()
        if elegida in {"1", "2", "3"}:
            break
    comentario = input("> Comentario (opcional, Enter para omitir): ").strip()
    return {"decision": opciones[int(elegida) - 1], "comentario": comentario}


def correr(app, pid: str, datos: dict, auto: bool) -> dict:
    # Un thread_id por preconsulta: es la "carpeta" donde el checkpointer
    # guarda el estado mientras el flujo está pausado.
    config = {"configurable": {"thread_id": f"{pid}-{uuid.uuid4().hex[:8]}"}}
    print(f"\n########## Preconsulta {pid} ##########")
    r = app.invoke({"patient_id": pid, "datos": datos}, config)
    while "__interrupt__" in r:
        pedido = r["__interrupt__"][0].value
        if pedido["tipo"] == "revision":
            mostrar_resumen(r)
        r = app.invoke(Command(resume=responder(pedido, auto)), config)
    return r


def guardar(r: dict):
    # Cada corrida queda guardada con el texto exacto (sirve de evidencia).
    SALIDAS.mkdir(exist_ok=True)
    archivo = SALIDAS / f"{r['patient_id']}.json"
    archivo.write_text(json.dumps(r, ensure_ascii=False, indent=2, default=str),
                       encoding="utf-8", newline="\n")
    print(f"(Guardado en salidas/{archivo.name})")


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # tildes y símbolos bien en Windows
    ap = argparse.ArgumentParser()
    ap.add_argument("patient_id", nargs="?")
    ap.add_argument("--todos", action="store_true")
    ap.add_argument("--auto", action="store_true", help="responder las pausas automáticamente")
    ap.add_argument("--grafo", action="store_true")
    ap.add_argument("--dato", action="append", default=[], help="campo=valor")
    args = ap.parse_args()

    app = construir_grafo()
    if args.grafo:
        print(app.get_graph().draw_mermaid())
        return
    ids = list(cargar_pacientes()) if args.todos else [args.patient_id]
    datos = dict(d.split("=", 1) for d in args.dato)
    for pid in ids:
        r = correr(app, pid, datos, args.auto)
        print(f"\nRevisión del médico: {r['revision']['descripcion']}"
              + (f" · «{r['revision']['comentario']}»" if r["revision"]["comentario"] else ""))
        guardar(r)


if __name__ == "__main__":
    main()
