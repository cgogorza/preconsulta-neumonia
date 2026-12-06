"""Corre el flujo de la preconsulta para un paciente y muestra cada paso.

Uso:
  python scripts/correr_caso.py P-0217
  python scripts/correr_caso.py P-0388 --dato temp=37.6     (corrige un dato)
  python scripts/correr_caso.py --todos
  python scripts/correr_caso.py --grafo                     (dibuja el grafo en Mermaid)
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.agente import cargar_pacientes, construir_grafo  # noqa: E402


def mostrar(r: dict):
    p = r["paciente"]
    print(f"\n=== {p['nombre']} ({p['patient_id']}) · {p['edad']} años · {p['sexo']} ===")
    print(f"Motivo: {r['datos']['motivo']}")

    v = r["validacion"]
    for e in v["errores"]:
        sug = f" ¿Quiso decir {e['sugerencia']}?" if "sugerencia" in e else ""
        print(f"  [ERROR] {e['mensaje']}{sug}")
    if v["faltantes"]:
        print("  [FALTA] " + ", ".join(f["etiqueta"] for f in v["faltantes"]))

    if r["estado_final"] == "requiere_repregunta":
        print("→ Flujo detenido: hay que repreguntar al paciente antes de usar el modelo.")
        return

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


SALIDAS = ROOT / "salidas"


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
        r = app.invoke({"patient_id": pid, "datos": datos})
        mostrar(r)
        guardar(r)


if __name__ == "__main__":
    main()
