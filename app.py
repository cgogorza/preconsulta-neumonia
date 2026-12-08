"""Paso 5 · Interfaz en Streamlit para probar el flujo completo.

Usa el mismo grafo de LangGraph que scripts/correr_caso.py y eval/benchmark.py:
no hay nada simulado. Las pausas del agente (repregunta al paciente y revisión
del médico) se muestran como formularios y botones.

Pantallas (siguen el prototipo de la cátedra):
  - Paciente:  completa la preconsulta y responde las repreguntas.
  - Médico:    revisa el resumen, su evidencia y lo marca como revisado.
  - Cómo se generó: la traza del flujo (entradas, verificación, reintentos).
  - Explicabilidad: SHAP de la predicción, "¿qué cambiaría?" y fairness (extensión).

Uso:  streamlit run app.py      (en Windows: py -m streamlit run app.py)
"""
import html
import json
import sys
import uuid
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from langgraph.types import Command  # noqa: E402

from src.agente import DECISIONES_MEDICO, MAX_INTENTOS, MAX_REPREGUNTAS, cargar_pacientes, construir_grafo  # noqa: E402
from src.explicacion import explicar  # noqa: E402
from src.modelo import predecir  # noqa: E402
from src.resumen import INSTRUCCIONES, armar_entrada  # noqa: E402
from src.validacion import NUMERICOS, SI_NO, validar_preconsulta  # noqa: E402

st.set_page_config(page_title="Preconsulta · neumonía", page_icon="🩺", layout="wide")

# ---------- Estilo: el mismo código de colores por fuente que el prototipo ----------
st.html("""<style>
.chip{font:500 12px/1 ui-monospace,Menlo,Consolas,monospace;padding:3px 7px;border-radius:5px;white-space:nowrap;margin-left:3px}
.c-pac{color:#9A6400;background:#9A640020} .c-cla{color:#6B45A8;background:#6B45A820} .c-his{color:#1B7A6A;background:#1B7A6A20}
.inf{font-size:12px;color:#9A6400;font-style:italic;margin-left:6px}
.fuente{font-weight:600;font-size:14px} .f-pac{color:#9A6400} .f-cla{color:#6B45A8} .f-his{color:#1B7A6A}
.sent{font-size:16px;line-height:1.6;margin:0 0 10px 0}
.gauge{position:relative;height:8px;border-radius:4px;background:#E5EAEE;margin:14px 0 4px}
.gauge .marca{position:absolute;top:-4px;width:3px;height:16px;background:#18222B;border-radius:1px}
.gauge .umbral{position:absolute;top:-4px;height:16px;border-left:2px dashed #5E6B76}
.escala{display:flex;justify-content:space-between;font-size:11px;color:#5E6B76}
.nota{border:1px solid #DCE2E6;border-radius:8px;padding:10px 12px;margin-bottom:8px;font-size:14px}
.nota b{color:#1B7A6A;font-family:ui-monospace,Menlo,Consolas,monospace;font-weight:500}
.nota small{color:#5E6B76}
.wf{display:grid;grid-template-columns:220px 1fr 64px;gap:6px 12px;align-items:center;font-size:14px}
.wf small{display:block;color:#5E6B76;font-size:12px}
.wf .pista{position:relative;height:14px}
.wf .pista::after{content:"";position:absolute;left:50%;top:-4px;bottom:-4px;border-left:1px solid #C9D1D7}
.wf .pista i{position:absolute;top:1px;height:12px;border-radius:2px}
.wf .v{font:13px ui-monospace,Menlo,Consolas,monospace;text-align:right}
</style>""")

ETIQUETA_SI_NO = ["sí", "no", "no sé"]


# ---------- Recursos compartidos ----------
@st.cache_resource
def grafo():
    # Un solo grafo (con su checkpointer) para toda la app: cada preconsulta
    # tiene su propio thread_id, así que no se mezclan entre sí.
    return construir_grafo()


@st.cache_data
def metricas():
    return json.loads((ROOT / "models" / "metricas.json").read_text(encoding="utf-8"))


@st.cache_data
def fairness():
    archivo = ROOT / "models" / "fairness.json"
    return json.loads(archivo.read_text(encoding="utf-8")) if archivo.exists() else None


PACIENTES = cargar_pacientes()
ss = st.session_state
ss.setdefault("casos", {})  # patient_id -> {"config", "r", "error"}


def pedido(r: dict | None):
    """Lo que el flujo pausado está esperando (o None si no está pausado)."""
    if r and r.get("__interrupt__"):
        return r["__interrupt__"][0].value
    return None


def etapa(pid: str) -> str:
    caso = ss.casos.get(pid)
    if not caso or not caso.get("r"):
        return "sin_enviar"
    p = pedido(caso["r"])
    if p:
        return p["tipo"]  # "repregunta" o "revision"
    return "terminado"


def ejecutar(pid: str, entrada):
    """Arranca o retoma el flujo y guarda el resultado en la sesión."""
    caso = ss.casos.setdefault(pid, {})
    if "config" not in caso or not isinstance(entrada, Command):
        caso["config"] = {"configurable": {"thread_id": f"app-{pid}-{uuid.uuid4().hex[:8]}"}}
    caso["error"] = None
    with st.spinner("Procesando: valido los datos, ejecuto el modelo, busco antecedentes y genero el resumen…"):
        try:
            caso["r"] = grafo().invoke(entrada, caso["config"])
        except Exception as e:  # noqa: BLE001
            caso["error"] = f"{type(e).__name__}: {e}"


# ---------- Piezas de presentación ----------
def chip(fuente: str) -> str:
    if fuente == "PACIENTE":
        return '<span class="chip c-pac">Paciente</span>'
    if fuente == "CLASIFICADOR":
        return '<span class="chip c-cla">Clasificador</span>'
    if fuente == "HISTORIAL":
        return '<span class="chip c-his">Historial: sin antecedentes</span>'
    return f'<span class="chip c-his">{html.escape(fuente)}</span>'


def oracion(o: dict) -> str:
    inf = '<span class="inf">inferencia</span>' if o["inferencia"] else ""
    return f'<p class="sent">{html.escape(o["texto"])} {"".join(chip(f) for f in o["fuentes"])}{inf}</p>'


def barra(p: float, umbral: float) -> str:
    return (f'<div class="gauge"><span class="umbral" style="left:{umbral * 100:.1f}%"></span>'
            f'<span class="marca" style="left:calc({p * 100:.1f}% - 1px)"></span></div>'
            f'<div class="escala"><span>0</span><span>umbral {str(umbral).replace(".", ",")}</span><span>1</span></div>')


def tarjeta_nota(n: dict, extra: str = "") -> str:
    return (f'<div class="nota"><b>{n["note_id"]}</b> <small>· {n["fecha"]} · {html.escape(n["tipo"])}{extra}</small>'
            f'<br>{html.escape(n["texto"])}</div>')


# ---------- Barra lateral ----------
with st.sidebar:
    st.markdown("### 🩺 Preconsulta")
    st.caption("Asistente previo a la consulta · neumonía\n\nPrototipo académico con historias clínicas **simuladas**.")
    pid = st.selectbox("Paciente", list(PACIENTES),
                       format_func=lambda k: f"{PACIENTES[k]['nombre']} ({k})")
    st.caption(PACIENTES[pid]["descripcion"])
    pantalla = st.radio("Pantalla", ["Paciente", "Médico", "Cómo se generó", "Explicabilidad"])
    st.divider()
    st.markdown("**Para probar**")
    st.caption("✅ Caso exitoso: **Paciente simulada A**, enviar el formulario tal cual.\n\n"
               "⚠️ Caso problemático: **Paciente simulado B**, que escribe 3.76 °C: el flujo se pausa "
               "y repregunta antes de ejecutar el modelo.")
    if st.button("Empezar de nuevo con este paciente", width="stretch"):
        ss.casos.pop(pid, None)
        st.rerun()

paciente = PACIENTES[pid]
caso = ss.casos.get(pid, {})
r = caso.get("r")
if caso.get("error"):
    st.error(f"Ocurrió un error al ejecutar el flujo: {caso['error']}\n\n"
             "Revisá que el archivo .env tenga GROQ_API_KEY y que haya conexión a internet.")


# ======================================================================
# PACIENTE
# ======================================================================
def pantalla_paciente():
    st.header("Antes de tu consulta")
    et = etapa(pid)

    if et == "sin_enviar":
        st.write("Completá lo que puedas. **Si no tenés un dato, dejalo vacío o escribí «no sé»**: "
                 "es mejor que adivinar.")
        d = paciente["preconsulta"]
        with st.form("preconsulta"):
            st.subheader("Qué te pasa")
            datos = {"motivo": st.text_area("Contanos con tus palabras", d["motivo"], height=80),
                     "sintomas": st.text_input("Síntomas", d["sintomas"])}
            cols = st.columns(4)
            for col, (campo, etiqueta) in zip(cols, SI_NO.items()):
                actual = d.get(campo, "no sé")
                datos[campo] = col.radio(etiqueta, ETIQUETA_SI_NO, horizontal=True,
                                         index=ETIQUETA_SI_NO.index(actual) if actual in ETIQUETA_SI_NO else 2)
            st.subheader("Mediciones en casa")
            ayudas = {"temp": "Última medición", "spo2": "Oxímetro de dedo, en reposo",
                      "fr": "Contá 30 s y multiplicá por 2", "fc": "Contá 30 s y multiplicá por 2"}
            cols = st.columns(4)
            for col, (campo, (etiqueta, unidad, *_)) in zip(cols, NUMERICOS.items()):
                datos[campo] = col.text_input(f"{etiqueta} ({unidad})", d.get(campo, ""), help=ayudas[campo])
            st.subheader("Tu salud en general")
            c1, c2, c3 = st.columns(3)
            datos["cronicas"] = c1.text_input("Enfermedades crónicas", d["cronicas"])
            datos["medicacion"] = c2.text_input("Medicación habitual", d["medicacion"])
            datos["alergias"] = c3.text_input("Alergias a medicamentos", d["alergias"], help="Si no sabés, escribí «no sé»")
            enviado = st.form_submit_button("Enviar al equipo médico", type="primary")
        st.caption("Los datos vienen precargados con el caso de demostración: podés cambiarlos.")
        if enviado:
            ejecutar(pid, {"patient_id": pid, "datos": datos})
            st.rerun()
        return

    if et == "repregunta":
        p = pedido(r)
        reps = r.get("repreguntas", {}).get(p["campo"], 0)
        st.warning(f"**Revisemos un dato.** {p['pregunta']}", icon="⚠️")
        st.caption(f"Repregunta {reps + 1} de {MAX_REPREGUNTAS} para este dato. Mientras tanto, el flujo está "
                   "**pausado**: el modelo todavía no se ejecutó.")
        c1, c2 = st.columns([2, 3])
        if p["sugerencia"] is not None:
            if c1.button(f"Sí, es {str(p['sugerencia']).replace('.', ',')}", type="primary"):
                ejecutar(pid, Command(resume="sí"))
                st.rerun()
        with c2.form("repregunta", clear_on_submit=True):
            valor = st.text_input("Otro valor")
            if st.form_submit_button("Enviar este valor") and valor.strip():
                ejecutar(pid, Command(resume=valor))
                st.rerun()
        if c1.button("No lo sé"):
            ejecutar(pid, Command(resume="no sé"))
            st.rerun()
        return

    st.success("**Enviado al equipo médico.** Te van a llamar por tu nombre.", icon="✅")
    st.caption("Esta pantalla no muestra resultados: son para el profesional. Pasá a la pantalla **Médico** "
               "en la barra lateral para ver el resumen.")
    for reg in r.get("registro_repreguntas", []):
        if "resultado" in reg:
            st.caption(f"• {reg['campo']}: {reg['resultado']}")
        else:
            st.caption(f"• Corregiste {reg['campo']}: «{reg['valor_original']}» → «{reg['nuevo_valor']}»")


# ======================================================================
# MÉDICO
# ======================================================================
def pantalla_medico():
    p = paciente
    st.header(f"{p['nombre']}  ·  {p['patient_id']}")
    st.caption(f"{p['edad']} años · {'femenino' if p['sexo'] == 'F' else 'masculino'}")
    et = etapa(pid)
    if et in ("sin_enviar", "repregunta"):
        st.info("Todavía no hay resumen: el paciente tiene que completar la preconsulta"
                + (" y responder la repregunta pendiente." if et == "repregunta" else ".")
                + " Andá a la pantalla **Paciente**.", icon="ℹ️")
        return

    res, ver, pred, hist = r["resumen"], r["verificacion"], r["prediccion"], r["historial"]

    # --- Resumen ---
    with st.container(border=True):
        c1, c2 = st.columns([3, 2])
        c1.subheader("Resumen para revisión")
        c2.markdown(":gray-badge[Generado por LLM · no es un diagnóstico]")
        st.html("".join(oracion(o) for o in res["oraciones"]))
        st.markdown(":red[**Falta confirmar**]")
        if res["falta_confirmar"]:
            st.markdown("\n".join(f"- {f}" for f in res["falta_confirmar"]))
        else:
            st.caption("Nada.")

        if ver["ok"]:
            st.success(f"Pasó la verificación automática ({len(ver['chequeos'])} chequeos) "
                       f"en el intento {r['intentos']}.", icon="✅")
        else:
            st.error(f"**No pasó la verificación automática** después de {r['intentos']} intentos. "
                     "Revisalo con cuidado.", icon="⚠️")
        with st.expander("Ver los chequeos de la verificación"):
            for c in ver["chequeos"]:
                st.markdown(f"{'✅' if c['ok'] else '❌'} {c['nombre']}" + (f" — {c['detalle']}" if c["detalle"] else ""))
            for reg in r.get("registro_verificaciones", []):
                if reg["fallas"]:
                    st.caption(f"Intento {reg['intento']} rechazado: {'; '.join(reg['fallas'])}")

        # --- Revisión del médico (la pausa final del flujo) ---
        if et == "revision":
            comentario = st.text_input("Comentario (opcional)")
            cols = st.columns(3)
            for col, (clave, desc) in zip(cols, DECISIONES_MEDICO.items()):
                etiqueta = {"revisado": "Marcar como revisado", "editar": "Editar",
                            "prediccion_incorrecta": "Predicción incorrecta"}[clave]
                if col.button(etiqueta, type="primary" if clave == "revisado" else "secondary",
                              width="stretch"):
                    ejecutar(pid, Command(resume={"decision": clave, "comentario": comentario}))
                    st.rerun()
        else:
            rev = r["revision"]
            st.info(f"**{rev['descripcion']}**" + (f" · «{rev['comentario']}»" if rev["comentario"] else ""), icon="🩺")

    # --- Evidencia: las tres fuentes ---
    c1, c2, c3 = st.columns(3)
    with c1.container(border=True):
        st.html('<span class="fuente f-pac">● Paciente</span>')
        d = r["datos"]
        st.markdown(f"**Motivo:** {d['motivo']}\n\n**Síntomas:** {d['sintomas']}\n\n"
                    f"**Crónicas:** {d['cronicas']}\n\n**Medicación:** {d['medicacion']}")
        val = r["validacion"]["valores"]
        signos = []
        for campo, (etiqueta, unidad, *_) in NUMERICOS.items():
            signos.append(f"{etiqueta}: " + (f"{val[campo]:g} {unidad}".replace(".", ",") if val[campo] is not None
                                             else ":red[falta]"))
        st.markdown("\n".join(f"- {s}" for s in signos))
        for reg in r.get("registro_repreguntas", []):
            if "resultado" in reg:
                st.markdown(f":orange-badge[repregunta] {reg['campo']}: {reg['resultado']}")
            else:
                st.markdown(f":orange-badge[corregido] {reg['campo']}: «{reg['valor_original']}» → «{reg['nuevo_valor']}»")
        for f in r["validacion"]["faltantes"]:
            st.markdown(f":red-badge[falta] {f['etiqueta']}")

    with c2.container(border=True):
        st.html('<span class="fuente f-cla">● Clasificador</span>')
        st.markdown(f"## {pred['probabilidad_texto']}")
        st.markdown(":red-badge[Por encima del umbral]" if pred["sobre_umbral"] else ":green-badge[Por debajo del umbral]")
        st.html(barra(pred["probabilidad"], pred["umbral"]))
        if pred["variables_faltantes"]:
            st.caption("Sin dato: " + ", ".join(pred["variables_faltantes"])
                       + ". XGBoost las procesa por la rama de faltantes que aprendió al entrenar.")
        m = metricas()
        with st.expander("Desempeño del clasificador (test)"):
            t = m["test"]
            st.markdown(f"{m['modelo']} · test n = {m['n_test']}\n\n"
                        f"- AUROC **{t['auroc']}**\n- Sensibilidad **{t['sensibilidad']}** · "
                        f"Especificidad **{t['especificidad']}**\n- VPP **{t['vpp']}** · Brier **{t['brier']}**")
            st.caption(f"Objetivo: {m['objetivo']}. Umbral elegido: {m['criterio_umbral']}.")

    with c3.container(border=True):
        st.html('<span class="fuente f-his">● Historial</span>')
        citadas = {f for o in res["oraciones"] for f in o["fuentes"] if f.startswith("N-")}
        por_id = {n["note_id"]: n for n in hist["recuperadas"]}
        if citadas:
            st.html("".join(tarjeta_nota(por_id[i]) for i in sorted(citadas) if i in por_id))
        else:
            st.html(f'<div class="nota"><small>Sin antecedentes relevantes en las {hist["indexadas"]} notas '
                    f'de este paciente.</small></div>')
        for dsc in res["notas_descartadas"]:
            st.caption(f"El LLM descartó **{dsc['note_id']}**: {dsc['motivo']}")
        st.caption(f"Búsqueda limitada a {pid}.")


# ======================================================================
# CÓMO SE GENERÓ
# ======================================================================
def dot_del_grafo() -> str:
    g = grafo().get_graph()
    lineas = ['digraph G { rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#EEF2F4", '
              'fontname="Helvetica", fontsize=11]; edge [fontname="Helvetica", fontsize=9];']
    for e in g.edges:
        estilo = ' [style=dashed]' if e.conditional else ""
        lineas.append(f'"{e.source}" -> "{e.target}"{estilo};')
    lineas.append('"repreguntar" [fillcolor="#F5E3B3"]; "revision_medico" [fillcolor="#F5E3B3"]; }')
    return "\n".join(lineas)


def pantalla_traza():
    st.header("Cómo se generó el resumen")
    st.write("El flujo es un **grafo de LangGraph**. Las flechas punteadas son decisiones (aristas condicionales); "
             "los nodos amarillos son las **pausas** en las que interviene una persona.")
    st.graphviz_chart(dot_del_grafo())
    if etapa(pid) in ("sin_enviar", "repregunta"):
        st.info("Completá la preconsulta del paciente para ver la traza de este caso.", icon="ℹ️")
        return

    st.subheader("1 · Validación y repreguntas")
    regs = r.get("registro_repreguntas", [])
    st.write(f"{len(regs)} repreguntas (máximo {MAX_REPREGUNTAS} por dato)." if regs else "No hizo falta repreguntar.")
    for reg in regs:
        st.json(reg, expanded=False)

    st.subheader("2 · Clasificador")
    st.json(r["prediccion"])

    st.subheader("3 · Historial (RAG)")
    h = r["historial"]
    st.write(f"Búsqueda semántica en Chroma, filtrada por `patient_id = {pid}`: {h['indexadas']} notas indexadas, "
             f"umbral de similitud {h['umbral']}.")
    st.caption(f"Consulta: «{h['consulta']}»")
    filas = ([{"nota": n["note_id"], "tipo": n["tipo"], "score": n["score"], "resultado": "superó el umbral"}
              for n in h["recuperadas"]]
             + [{"nota": n["note_id"], "tipo": n["tipo"], "score": n["score"], "resultado": "debajo del umbral"}
                for n in h["descartadas"]])
    st.dataframe(filas, hide_index=True, width="stretch")

    st.subheader("4 · Resumen con el LLM")
    with st.expander("Instrucciones fijas del LLM"):
        st.code(INSTRUCCIONES, language=None, wrap_lines=True)
    with st.expander("Entrada que recibió el LLM"):
        st.json(armar_entrada(r))
    with st.expander("Salida estructurada del LLM"):
        st.json(r["resumen"])

    st.subheader("5 · Verificación")
    st.write(f"Intentos: {r['intentos']} de {MAX_INTENTOS}.")
    for reg in r.get("registro_verificaciones", []):
        st.markdown(f"- Intento {reg['intento']}: " + ("aprobado" if not reg["fallas"] else "rechazado — " + "; ".join(reg["fallas"])))

    st.subheader("6 · Revisión del médico")
    st.write(r["revision"]["descripcion"] if r.get("revision") else "Pendiente (pantalla Médico).")


# ======================================================================
# EXPLICABILIDAD (extensión)
# ======================================================================
SUBE, BAJA = "#B4442E", "#2A6FB0"


def barras_shap(aportes: list) -> str:
    tope = max(0.3, *(abs(a["aporte"]) for a in aportes))
    filas = []
    for a in aportes:
        color, lado = (SUBE, "left") if a["aporte"] >= 0 else (BAJA, "right")
        ancho = abs(a["aporte"]) / tope * 48
        nota = " · faltante" if a["faltante"] else ""
        filas.append(f'<span>{a["etiqueta"]}<small>{a["valor"]}{nota}</small></span>'
                     f'<span class="pista"><i style="{lado}:50%;width:{ancho:.1f}%;background:{color}"></i></span>'
                     f'<span class="v" style="color:{color}">{a["aporte"]:+.2f}</span>')
    return f'<div class="wf">{"".join(filas)}</div>'


def valores_del_paciente() -> tuple[dict, str]:
    """Los valores con los que se explica: los del flujo, si ya corrió; si no, los declarados."""
    if r and r.get("validacion") and not r["validacion"]["errores"]:
        return r["validacion"]["valores"], "los datos validados de la preconsulta de este paciente"
    v = validar_preconsulta(paciente["preconsulta"], paciente["edad"])
    if v["errores"]:
        # Caso B: el dato inválido queda como faltante hasta que el paciente lo corrija.
        for e in v["errores"]:
            v["valores"][e["campo"]] = None
        return v["valores"], ("los datos declarados (todavía sin corregir: "
                              + ", ".join(e["campo"] for e in v["errores"]) + " se toma como faltante)")
    return v["valores"], "los datos declarados en la preconsulta de demostración"


def pantalla_explica():
    st.header("Explicabilidad y fairness")
    st.caption("Extensión del TP: explicar una predicción individual, comparar errores entre subgrupos y analizar fairness.")
    t1, t2, t3 = st.tabs(["Por qué dio esta probabilidad", "¿Qué cambiaría?", "Errores y fairness"])

    valores, origen = valores_del_paciente()

    with t1:
        e = explicar(valores)
        st.subheader(f"{paciente['nombre']}: probabilidad {str(e['probabilidad']).replace('.', ',')}")
        st.write(f"Aporte de cada variable (**valores SHAP**, calculados con TreeSHAP) desde el promedio del modelo, "
                 f"**{str(e['base_probabilidad']).replace('.', ',')}**. Se usan {origen}.")
        st.html(f'<p style="font-size:13px;color:#5E6B76">'
                f'<span style="color:{SUBE}">■</span> sube la probabilidad · '
                f'<span style="color:{BAJA}">■</span> la baja</p>' + barras_shap(e["aportes"]))
        st.caption(f"Los aportes están en log-odds, la escala interna del modelo: valor base ({e['base_logodds']:+.2f}) "
                   f"+ suma de los aportes = {e['logodds']:+.2f} → probabilidad {e['probabilidad']}.")
        faltan = [a["etiqueta"] for a in e["aportes"] if a["faltante"]]
        if faltan:
            st.warning(f"**Variables sin dato: {', '.join(faltan)}.** XGBoost las manda por la rama de faltantes que "
                       "aprendió al entrenar; su aporte **no equivale a un valor normal**. En el entrenamiento, la "
                       "temperatura nunca faltaba, así que su aporte cuando falta es arbitrario (hallazgo 11).", icon="⚠️")
        f = fairness()
        if f:
            with st.expander("Importancia global: qué variables pesan más en todo el test"):
                st.bar_chart({i["etiqueta"]: i["media_abs_shap"] for i in f["importancia_global"]},
                             horizontal=True, x_label="promedio de |aporte SHAP|")

    with t2:
        st.write("Mové los valores y mirá cómo responde el clasificador. Sirve para ver **cuánto depende la "
                 "predicción de una medición casera**.")
        original = predecir(valores)
        clave = f"sim_{pid}"
        if st.button("Volver a los valores del paciente"):
            for k in list(ss.keys()):
                if k.startswith(clave):
                    del ss[k]
        c1, c2 = st.columns([3, 2])
        sim = {"edad": valores["edad"]}
        with c1:
            rangos = {"temp": (35.0, 41.0, 0.1), "spo2": (80, 100, 1), "fr": (10, 40, 1), "fc": (50, 140, 1)}
            for campo, (etiqueta, unidad, *_) in NUMERICOS.items():
                lo, hi, paso = rangos[campo]
                actual = valores.get(campo)
                a, b = st.columns([4, 1])
                falta = b.checkbox("sin dato", value=actual is None, key=f"{clave}_{campo}_nd")
                inicial = (actual if actual is not None else (lo + hi) / 2)
                inicial = type(lo)(min(max(inicial, lo), hi))
                v = a.slider(f"{etiqueta} ({unidad})", lo, hi, inicial, paso, key=f"{clave}_{campo}", disabled=falta,
                             format="%.1f" if campo == "temp" else "%d")
                sim[campo] = None if falta else v
            cols = st.columns(4)
            for col, (campo, etiqueta) in zip(cols, SI_NO.items()):
                sim[campo] = int(col.toggle(etiqueta, value=bool(valores.get(campo)), key=f"{clave}_{campo}"))
        nuevo = predecir(sim)
        with c2.container(border=True):
            st.markdown("**Probabilidad de neumonía**")
            st.markdown(f"## {nuevo['probabilidad_texto']}")
            st.html(barra(nuevo["probabilidad"], nuevo["umbral"]))
            d = nuevo["probabilidad"] - original["probabilidad"]
            st.caption("Igual que el paciente." if abs(d) < 0.005 else
                       f"{d:+.2f} respecto del paciente ({original['probabilidad_texto']}).".replace(".", ","))
            if nuevo["sobre_umbral"] != original["sobre_umbral"]:
                st.warning("Con estos valores, la predicción **cruza el umbral**.", icon="↔️")
            st.caption("Con árboles, la respuesta cambia a saltos: mover un valor un poco puede no cambiar nada, "
                       "y cruzar un corte del árbol puede cambiar mucho.")
        with st.expander("Aportes SHAP con los valores simulados"):
            st.html(barras_shap(explicar(sim)["aportes"]))

    with t3:
        f = fairness()
        if not f:
            st.info("Falta generar el análisis: corré `python scripts/analizar_fairness.py`.", icon="ℹ️")
            return
        st.write(f"Errores en el conjunto de **test** (n = {f['n_test']}, umbral {str(f['umbral']).replace('.', ',')}), "
                 "por subgrupo. Métricas calculadas con **fairlearn** (`MetricFrame`).")
        atributo = st.radio("Comparar por", ["grupo_edad", "sexo"], horizontal=True,
                            format_func=lambda a: {"grupo_edad": "Grupo de edad", "sexo": "Sexo"}[a])
        d = f["por_atributo"][atributo]
        tabla = [{"Grupo": g["grupo"], "n": g["n"], "Prevalencia": g["prevalencia"],
                  "Sensibilidad": g["sensibilidad"], "Falsos negativos": g["falsos_negativos"],
                  "Falsos positivos": g["falsos_positivos"], "VPP": g["vpp"],
                  "Tasa de alertas": g["tasa_alertas"], "Prob. media": g["probabilidad_media"]}
                 for g in d["grupos"]]
        st.dataframe(tabla, hide_index=True, width="stretch")
        c1, c2, c3 = st.columns(3)
        c1.metric("Diferencia de sensibilidad", d["diferencia_sensibilidad"],
                  help="Equal opportunity: diferencia máxima entre grupos. 0 = todos los grupos igual.")
        c2.metric("Diferencia de falsos positivos", d["diferencia_falsos_positivos"])
        c3.metric("Diferencia de tasa de alertas", d["diferencia_tasa_alertas"],
                  help="Demographic parity. Acá se espera que difiera: la prevalencia real difiere entre grupos.")

        grupo = st.selectbox("Matriz de confusión del grupo", [g["grupo"] for g in d["grupos"]])
        mz = next(g for g in d["grupos"] if g["grupo"] == grupo)["matriz"]
        st.dataframe([{"": "Tuvo neumonía", "Predice neumonía": f"{mz['tp']} (verdaderos positivos)",
                       "Predice no": f"{mz['fn']} (falsos negativos)"},
                      {"": "No tuvo", "Predice neumonía": f"{mz['fp']} (falsos positivos)",
                       "Predice no": f"{mz['tn']} (verdaderos negativos)"}], hide_index=True, width="stretch")

        edad = {g["grupo"]: g for g in f["por_atributo"]["grupo_edad"]["grupos"]}
        sexo = f["por_atributo"]["sexo"]
        j, v = edad["Menos de 40"], edad["65 o más"]
        st.subheader("Hallazgos")
        st.markdown(
            f"- **Menores de 40: se pierden muchas más neumonías.** Falsos negativos {j['falsos_negativos']:.0%} "
            f"contra {v['falsos_negativos']:.0%} en mayores de 65. Además, solo el {j['vpp']:.0%} de sus alertas son "
            "correctas.\n"
            f"- **Por sexo, la diferencia es mínima** (sensibilidad: diferencia de {sexo['diferencia_sensibilidad']}).\n"
            "- **Por qué:** el dataset sintético supone que en los jóvenes la neumonía es más leve («atípica»), "
            "con signos parecidos a los de un cuadro sin neumonía. Es un supuesto del generador, documentado: "
            "con datos reales habría que verificarlo.\n"
            "- **Qué se podría hacer:** un umbral más bajo para menores de 40 (más radiografías, menos neumonías "
            "perdidas), o más datos de jóvenes con neumonía. Cualquiera de las dos tiene costos que decide el equipo médico.\n"
            "- **Límite del análisis:** el dataset no tiene etnia ni nivel socioeconómico, así que no se pueden evaluar.")


{"Paciente": pantalla_paciente, "Médico": pantalla_medico, "Cómo se generó": pantalla_traza,
 "Explicabilidad": pantalla_explica}[pantalla]()
