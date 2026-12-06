"""Verifica el resumen del LLM con código, sin otro LLM.

Son los chequeos que pide la consigna para el tema médico:
  - que el resumen reproduzca el resultado del modelo de ML,
  - que cite notas del paciente correcto,
  - que indique qué datos faltan.
Más otros de control: que cada oración tenga fuente, que estén los signos
vitales declarados, que la fuente HISTORIAL se use bien y que, si no hay
notas pertinentes, lo diga.
"""
import unicodedata

FUENTES_FIJAS = {"PACIENTE", "CLASIFICADOR", "HISTORIAL"}

# Palabra clave que tiene que aparecer en "falta confirmar" por cada dato faltante.
CLAVE_FALTANTE = {
    "temp": ["temperatura"], "spo2": ["saturacion", "spo2", "spo₂"],
    "fr": ["respiratoria", "respiraciones"], "fc": ["cardiaca", "pulso"],
    "tos_prod": ["tos"], "disnea": ["aire", "disnea"], "pleur": ["dolor"],
    "epoc": ["epoc"], "alergias": ["alergia"],
}


def _sin_tildes(txt: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", txt.lower())
                   if unicodedata.category(c) != "Mn")


def verificar(resumen: dict, estado: dict) -> dict:
    recuperadas = {n["note_id"] for n in estado["historial"]["recuperadas"]}
    pertinentes = set(resumen["notas_pertinentes"])
    oraciones = resumen["oraciones"]
    citadas = {f for o in oraciones for f in o["fuentes"] if f not in FUENTES_FIJAS}
    chequeos = []

    def chequeo(nombre, ok, detalle=""):
        chequeos.append({"nombre": nombre, "ok": bool(ok), "detalle": detalle})

    # 1. Cada oración tiene al menos una fuente.
    sin_fuente = [o["texto"] for o in oraciones if not o["fuentes"]]
    chequeo("Todas las oraciones tienen fuente", not sin_fuente,
            f"Oraciones sin fuente: {sin_fuente}" if sin_fuente else "")

    # 2. Solo se citan notas recuperadas para ESTE paciente.
    ajenas = sorted(citadas - recuperadas)
    chequeo("Las notas citadas son del paciente y fueron recuperadas", not ajenas,
            f"Se citaron notas que no corresponden: {ajenas}" if ajenas else "")

    # 3. Las notas citadas están entre las que el LLM declaró pertinentes.
    no_declaradas = sorted(citadas - pertinentes)
    invalidas = sorted(pertinentes - recuperadas)
    chequeo("Las notas citadas fueron declaradas pertinentes", not no_declaradas and not invalidas,
            f"Citadas sin declararlas pertinentes: {no_declaradas}; pertinentes que no son candidatas: {invalidas}"
            if no_declaradas or invalidas else "")

    # 4. El resumen reproduce la probabilidad del clasificador.
    p_txt = estado["prediccion"]["probabilidad_texto"]
    variantes = {p_txt, p_txt.replace(",", ".")}
    del_clasificador = [o["texto"] for o in oraciones if "CLASIFICADOR" in o["fuentes"]]
    reproduce = any(v in t for t in del_clasificador for v in variantes)
    chequeo("Reproduce la probabilidad del clasificador", reproduce,
            "" if reproduce else f"Ninguna oración del clasificador menciona {p_txt}")

    # 5. Todos los datos faltantes figuran en "falta confirmar".
    texto_falta = _sin_tildes(" ".join(resumen["falta_confirmar"]))
    omitidos = [f["etiqueta"] for f in estado["validacion"]["faltantes"]
                if not any(k in texto_falta for k in CLAVE_FALTANTE[f["campo"]])]
    chequeo("Indica todos los datos faltantes", not omitidos,
            f"No figuran en 'falta confirmar': {omitidos}" if omitidos else "")

    # 6. Los signos vitales declarados aparecen con su valor en lo atribuido al paciente.
    #    (Hallazgo: el LLM omitió la saturación de 91 %, el dato más importante.)
    del_paciente = " ".join(o["texto"] for o in oraciones if "PACIENTE" in o["fuentes"])
    valores = estado["validacion"]["valores"]
    omitidos_vitales = []
    for campo, etiqueta in [("temp", "temperatura"), ("spo2", "saturación"),
                            ("fr", "frecuencia respiratoria"), ("fc", "frecuencia cardíaca")]:
        v = valores.get(campo)
        if v is None:
            continue
        txt = f"{v:g}"  # 38.9 -> "38.9", 91.0 -> "91"
        if txt not in del_paciente and txt.replace(".", ",") not in del_paciente:
            omitidos_vitales.append(f"{etiqueta} {txt.replace('.', ',')}")
    chequeo("Incluye los signos vitales declarados", not omitidos_vitales,
            f"Faltan en las oraciones del paciente: {omitidos_vitales}" if omitidos_vitales else "")

    # 7. La fuente HISTORIAL es solo para decir que no hay antecedentes.
    #    (Hallazgo: el LLM la usó para un dato que había declarado la paciente.)
    mal_historial = [o["texto"] for o in oraciones if "HISTORIAL" in o["fuentes"]] if pertinentes else []
    chequeo("La fuente HISTORIAL se usa solo si no hay antecedentes", not mal_historial,
            f"Hay notas pertinentes y estas oraciones citan HISTORIAL: {mal_historial}"
            if mal_historial else "")

    # 8. Si no hay notas pertinentes, lo dice explícitamente.
    if not pertinentes:
        dice = any("HISTORIAL" in o["fuentes"] for o in oraciones)
        chequeo("Informa que no hay antecedentes relevantes", dice,
                "" if dice else "No hay notas pertinentes y ninguna oración con fuente HISTORIAL lo informa")

    return {"ok": all(c["ok"] for c in chequeos), "chequeos": chequeos}
