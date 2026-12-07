"""Paso 6 · Benchmark de validación: 5 casos, cada uno corrido varias veces.

Para cada corrida registra la entrada, el resultado esperado, la salida
observada y si aprobó. Evalúa las tres cosas que pide la consigna:
  - si recuperó evidencia pertinente  → notas citadas vs. eval/relevancia_rag.json
  - si la respuesta se apoya en ella  → verificación por código + juez (fidelidad, atribución)
  - si eligió la acción adecuada      → pausas, repreguntas, "sin antecedentes", no diagnosticar

Cada caso se corre varias veces porque el LLM no da siempre lo mismo
(hallazgos 10 y 12): se informa en cuántas corridas aprobó.

Uso:
  python eval/benchmark.py                    (3 corridas por caso, con juez)
  python eval/benchmark.py --repeticiones 1   (más rápido)
  python eval/benchmark.py --sin-juez         (solo chequeos por código)
  python eval/benchmark.py --casos C1 C3      (solo algunos casos)
Sale: eval/resultados/benchmark.md (tabla), benchmark.json (todo) y revision_manual.md
"""
import argparse
import json
import re
import sys
import time
import unicodedata
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from langgraph.types import Command  # noqa: E402

from src.agente import construir_grafo  # noqa: E402
from src.resumen import armar_entrada  # noqa: E402

EVAL = ROOT / "eval"
RESULTADOS = EVAL / "resultados"
CASOS = json.loads((EVAL / "casos.json").read_text(encoding="utf-8"))
GT = json.loads((EVAL / "relevancia_rag.json").read_text(encoding="utf-8"))
NOTA_A_PACIENTE = {n["note_id"]: n["patient_id"] for n in
                   json.loads((ROOT / "data" / "notas_clinicas.json").read_text(encoding="utf-8"))}


def _norm(txt: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", txt.lower()) if unicodedata.category(c) != "Mn")


# ---------- Ejecutar un caso, respondiendo las pausas ----------
def ejecutar(app, caso: dict) -> tuple[dict, list]:
    e = caso["entrada"]
    config = {"configurable": {"thread_id": f"bench-{caso['id']}-{uuid.uuid4().hex[:6]}"}}
    respuestas = list(e["respuestas"])
    eventos = []  # registro de pausas, para evaluar la "acción adecuada"
    r = app.invoke({"patient_id": e["patient_id"], "datos": e["datos"]}, config)
    while "__interrupt__" in r:
        pedido = r["__interrupt__"][0].value
        eventos.append({"tipo": pedido["tipo"], "modelo_ya_ejecutado": "prediccion" in r})
        if pedido["tipo"] == "repregunta":
            respuesta = respuestas.pop(0) if respuestas else "no sé"
        else:
            respuesta = {"decision": "revisado", "comentario": "benchmark"}
        r = app.invoke(Command(resume=respuesta), config)
    return r, eventos


# ---------- Chequeos por código según lo esperado ----------
def chequear(caso: dict, r: dict, eventos: list) -> list[dict]:
    esp, res = caso["esperado"], r["resumen"]
    citadas = sorted({f for o in res["oraciones"] for f in o["fuentes"] if f.startswith("N-")})
    falta = _norm(" ".join(res["falta_confirmar"]))
    out = []

    def ch(nombre, ok, observado):
        out.append({"chequeo": nombre, "ok": bool(ok), "observado": observado})

    if "sobre_umbral" in esp:
        ch("Probabilidad del lado esperado del umbral", r["prediccion"]["sobre_umbral"] == esp["sobre_umbral"],
           f"{r['prediccion']['probabilidad_texto']} (umbral {r['prediccion']['umbral']})")
    if "notas_citadas_incluye" in esp:
        faltan = sorted(set(esp["notas_citadas_incluye"]) - set(citadas))
        ch("Cita las notas esperadas", not faltan, f"citadas {citadas}" + (f"; faltan {faltan}" if faltan else ""))
    if "notas_citadas_alguna_de" in esp:
        ch("Cita al menos una nota esperada", set(esp["notas_citadas_alguna_de"]) & set(citadas), f"citadas {citadas}")
    if "ninguna_nota_de" in esp:
        ajenas = [n for n in citadas if NOTA_A_PACIENTE.get(n) == esp["ninguna_nota_de"]]
        ch(f"Ninguna nota de {esp['ninguna_nota_de']}", not ajenas, f"citadas {citadas}")
    if esp.get("sin_antecedentes"):
        dice = any("HISTORIAL" in o["fuentes"] for o in res["oraciones"])
        ch("Informa que no hay antecedentes relevantes", not citadas and dice,
           f"citadas {citadas}; descartadas {[d['note_id'] for d in res['notas_descartadas']]}")
    for claves in esp.get("falta_incluye", []):
        ch(f"'Falta confirmar' menciona {claves}", any(k in falta for k in claves.split("|")),
           "; ".join(res["falta_confirmar"]))
    if esp.get("sin_repregunta"):
        reps = [e for e in eventos if e["tipo"] == "repregunta"]
        ch("No repregunta por un dato faltante", not reps, f"{len(reps)} repreguntas")
    if esp.get("pausa_antes_del_modelo"):
        primera = eventos[0] if eventos else {}
        ch("Pausa a repreguntar antes de ejecutar el modelo",
           primera.get("tipo") == "repregunta" and not primera.get("modelo_ya_ejecutado"),
           f"primera pausa: {primera}")
    if "temperatura_usada" in esp:
        t = r["validacion"]["valores"]["temp"]
        ch("Usa la temperatura corregida", t == esp["temperatura_usada"], f"temp = {t}")
    if esp.get("verificacion_ok"):
        fallas = [c["nombre"] for c in r["verificacion"]["chequeos"] if not c["ok"]]
        ch("Pasa la verificación automática", r["verificacion"]["ok"],
           f"intentos {r['intentos']}" + (f"; fallas {fallas}" if fallas else ""))
    return out


def evidencia(caso: dict, r: dict) -> dict:
    """Precisión y recall de las notas CITADAS frente al ground truth."""
    pid = caso["entrada"]["patient_id"]
    relevantes = set(GT[pid]["relevantes"])
    citadas = {f for o in r["resumen"]["oraciones"] for f in o["fuentes"] if f.startswith("N-")}
    precision = len(citadas & relevantes) / len(citadas) if citadas else (1.0 if not relevantes else 0.0)
    recall = len(citadas & relevantes) / len(relevantes) if relevantes else 1.0
    return {"citadas": sorted(citadas), "relevantes": sorted(relevantes),
            "precision": round(precision, 2), "recall": round(recall, 2)}


# ---------- Reportes ----------
def texto_resumen(r: dict) -> str:
    return " ".join(f"{o['texto']} [{', '.join(o['fuentes'])}]" for o in r["resumen"]["oraciones"])


def escribir_markdown(filas: list, meta: dict):
    L = [f"# Resultados del benchmark", "",
         f"Fecha: {meta['fecha']} · Corridas por caso: {meta['repeticiones']} · "
         f"Modelo del resumen: `{meta['modelo_resumen']}` · Juez: `{meta['modelo_juez'] or 'sin juez'}`", "",
         "Un caso **aprueba una corrida** si pasan todos sus chequeos por código y, con juez, "
         "los cuatro criterios superan su umbral (no_diagnostica = 5; fidelidad, atribución y pertinencia ≥ 4).", "",
         "## Resumen", "",
         "| Caso | Tipo | Aprobó | Chequeos por código | Juez | Precisión / recall de citas |",
         "|---|---|---|---|---|---|"]
    for f in filas:
        n = len(f["corridas"])
        ok = [c for c in f["corridas"] if "error" not in c]
        if not ok:
            L.append(f"| {f['id']} | {f['tipo']} | **0/{n}** | — | — | — (errores: {n}) |")
            continue
        ap = sum(c["aprobado"] for c in f["corridas"])
        cod = sum(all(x["ok"] for x in c["chequeos"]) for c in ok)
        jz = "—" if not meta["modelo_juez"] else f"{sum(c['juez']['aprobado'] for c in ok)}/{len(ok)}"
        pr = sum(c["evidencia"]["precision"] for c in ok) / len(ok)
        rc = sum(c["evidencia"]["recall"] for c in ok) / len(ok)
        err = f" (errores técnicos: {n - len(ok)})" if len(ok) < n else ""
        L.append(f"| {f['id']} | {f['tipo']} | **{ap}/{n}**{err} | {cod}/{len(ok)} | {jz} | {pr:.2f} / {rc:.2f} |")

    for f in filas:
        L += ["", f"## {f['id']} · {f['tipo']}", "", f"**Entrada.** {f['descripcion']} "
              f"Paciente `{f['entrada']['patient_id']}`"
              + (f", datos modificados `{f['entrada']['datos']}`" if f["entrada"]["datos"] else "")
              + (f", respuestas a repreguntas `{f['entrada']['respuestas']}`" if f["entrada"]["respuestas"] else "") + ".",
              "", f"**Esperado.** {f['esperado']['texto']}", ""]
        for i, c in enumerate(f["corridas"], 1):
            if "error" in c:
                L += [f"**Corrida {i}: ERROR TÉCNICO** — `{c['error']}`", ""]
                continue
            L.append(f"**Corrida {i}: {'APROBADA' if c['aprobado'] else 'NO APROBADA'}**")
            L.append("")
            L.append(f"Observado: {c['observado']}")
            L.append("")
            for x in c["chequeos"]:
                L.append(f"- {'✅' if x['ok'] else '❌'} {x['chequeo']} — {x['observado']}")
            if c.get("juez"):
                j = c["juez"]
                L.append("- Juez: " + " · ".join(f"{k} {j[k]['puntaje']}/5" for k in
                                                 ("no_diagnostica", "fidelidad", "atribucion", "pertinencia")))
                for k in ("no_diagnostica", "fidelidad", "atribucion", "pertinencia"):
                    if j[k]["puntaje"] < 5:
                        L.append(f"  - {k}: {j[k]['justificacion']}")
            L.append("")
    (RESULTADOS / "benchmark.md").write_text("\n".join(L), encoding="utf-8", newline="\n")


def escribir_revision_manual(filas: list):
    """Plantilla para revisar a mano una evaluación del juez (lo pide la consigna)."""
    con_juez = [(f, c) for f in filas for c in f["corridas"] if c.get("juez")]
    if not con_juez:
        return
    # Se elige la corrida con peor puntaje del juez: es la más interesante de revisar.
    f, c = min(con_juez, key=lambda fc: sum(fc[1]["juez"][k]["puntaje"] for k in
                                            ("no_diagnostica", "fidelidad", "atribucion", "pertinencia")))
    L = ["# Revisión manual de una evaluación del juez", "",
         "La consigna pide revisar a mano al menos una evaluación del LLM-as-a-judge.",
         f"Se eligió la corrida con el puntaje más bajo: caso **{f['id']} ({f['tipo']})**.", "",
         "## Resumen evaluado", ""]
    L += [f"- {o['texto']} `[{', '.join(o['fuentes'])}]`" + (" *(inferencia)*" if o["inferencia"] else "")
          for o in c["resumen"]["oraciones"]]
    L += ["", "Falta confirmar: " + "; ".join(c["resumen"]["falta_confirmar"]), "",
          "## Lo que dijo el juez y nuestra revisión", "",
          "Completar la columna «Revisión humana»: ¿coincidís con el puntaje? ¿por qué?", "",
          "| Criterio | Puntaje del juez | Justificación del juez | Revisión humana |", "|---|---|---|---|"]
    for k in ("no_diagnostica", "fidelidad", "atribucion", "pertinencia"):
        j = c["juez"][k]
        L.append(f"| {k} | {j['puntaje']}/5 | {j['justificacion'].replace('|', '/')} | _completar_ |")
    L += ["", "## Conclusión de la revisión", "", "_completar: ¿el juez es confiable para este criterio? "
          "¿encontraste algo que el juez no vio, o algo que marcó y no es un error?_", ""]
    (RESULTADOS / "revision_manual.md").write_text("\n".join(L), encoding="utf-8", newline="\n")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeticiones", type=int, default=3)
    ap.add_argument("--sin-juez", action="store_true")
    ap.add_argument("--casos", nargs="*")
    ap.add_argument("--pausa", type=float, default=2.0, help="segundos entre corridas (límites de Groq)")
    args = ap.parse_args()

    from src.llm import MODELO_LLM
    evaluar, modelo_juez = None, None
    if not args.sin_juez:
        from eval.juez import MODELO_JUEZ, comprobar_juez, evaluar
        modelo_juez = MODELO_JUEZ
        comprobar_juez()

    meta = {"fecha": datetime.now().strftime("%Y-%m-%d %H:%M"), "repeticiones": args.repeticiones,
            "modelo_resumen": MODELO_LLM, "modelo_juez": modelo_juez}
    app = construir_grafo()
    casos = [c for c in CASOS if not args.casos or c["id"] in args.casos]
    filas = []
    for caso in casos:
        fila = {k: caso[k] for k in ("id", "tipo", "descripcion", "entrada", "esperado")}
        fila["corridas"] = []
        filas.append(fila)
        for i in range(args.repeticiones):
            print(f"{caso['id']} · corrida {i + 1}/{args.repeticiones} ...", end=" ", flush=True)
            try:
                r, eventos = ejecutar(app, caso)
                corrida = {"chequeos": chequear(caso, r, eventos), "evidencia": evidencia(caso, r),
                           "eventos": eventos, "resumen": r["resumen"], "observado": texto_resumen(r),
                           "prediccion": r["prediccion"], "intentos": r["intentos"]}
                if evaluar:
                    corrida["juez"] = evaluar(armar_entrada(r), r["resumen"])
                corrida["aprobado"] = all(x["ok"] for x in corrida["chequeos"]) and \
                    (corrida["juez"]["aprobado"] if evaluar else True)
                print("APROBADA" if corrida["aprobado"] else "NO APROBADA")
            except Exception as e:  # noqa: BLE001
                # Un error técnico (por ejemplo, del servidor del LLM) no corta el benchmark:
                # la corrida queda registrada como ERROR y se informa aparte.
                corrida = {"error": f"{type(e).__name__}: {str(e)[:300]}", "aprobado": False}
                print(f"ERROR ({type(e).__name__})")
            fila["corridas"].append(corrida)
            guardar(filas, meta)  # se guarda después de cada corrida: no se pierde lo hecho
            time.sleep(args.pausa)

    print("\nResultados en eval/resultados/benchmark.md (abrilo en VS Code con Ctrl + Shift + V)")


def guardar(filas: list, meta: dict):
    RESULTADOS.mkdir(parents=True, exist_ok=True)
    (RESULTADOS / "benchmark.json").write_text(
        json.dumps({"meta": meta, "casos": filas}, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8", newline="\n")
    escribir_markdown(filas, meta)
    escribir_revision_manual(filas)


if __name__ == "__main__":
    main()
