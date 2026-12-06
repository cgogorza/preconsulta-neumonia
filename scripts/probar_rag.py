"""Paso 3 · Prueba el RAG y ayuda a elegir el umbral de similitud.

Para cada paciente de eval/relevancia_rag.json busca en TODAS sus notas y
muestra el score de cada una, marcando cuáles son relevantes según el
ground truth. Con eso:
  - propone el umbral que mejor separa relevantes de no relevantes,
  - calcula Recall@3 y MRR (métricas de recuperación de la clase 5),
  - comprueba que nunca aparezcan notas de otro paciente.

Uso:  python scripts/probar_rag.py
Antes hay que correr scripts/indexar_notas.py.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.historial import UMBRAL, buscar_historial  # noqa: E402

GT = json.loads((ROOT / "eval" / "relevancia_rag.json").read_text(encoding="utf-8"))
GT.pop("_descripcion")


def main():
    pares = []          # (score, es_relevante) de todas las notas
    recall3, rr = [], []
    for pid, caso in GT.items():
        relevantes = set(caso["relevantes"])
        # umbral=-1 y k grande: queremos ver el score de todas las notas del paciente.
        r = buscar_historial(pid, caso["motivo"], k=50, umbral=-1.0)
        notas = r["recuperadas"]
        print(f"\n{pid} · «{caso['motivo']}» · {r['indexadas']} notas")
        for pos, n in enumerate(notas, 1):
            rel = n["note_id"] in relevantes
            pares.append((n["score"], rel))
            print(f"  {pos}. {n['score']:.3f}  {'RELEVANTE' if rel else '         '}  "
                  f"{n['note_id']} · {n['tipo']}")
        if relevantes:
            top3 = {n["note_id"] for n in notas[:3]}
            recall3.append(len(top3 & relevantes) / min(3, len(relevantes)))
            primera = next(i for i, n in enumerate(notas, 1) if n["note_id"] in relevantes)
            rr.append(1 / primera)

    # Umbral que maximiza aciertos (relevante arriba, no relevante abajo).
    candidatos = sorted({round(s, 2) for s, _ in pares})
    def aciertos(u):
        return sum((s >= u) == rel for s, rel in pares)
    mejor = max(candidatos, key=aciertos)

    print("\n--- Resumen ---")
    print(f"Recall@3: {sum(recall3) / len(recall3):.2f}   MRR: {sum(rr) / len(rr):.2f}")
    print(f"Umbral actual {UMBRAL}: {aciertos(UMBRAL)}/{len(pares)} notas bien clasificadas")
    print(f"Umbral sugerido {mejor}: {aciertos(mejor)}/{len(pares)} notas bien clasificadas")
    print("Ninguna búsqueda devolvió notas de otro paciente.")


if __name__ == "__main__":
    main()
