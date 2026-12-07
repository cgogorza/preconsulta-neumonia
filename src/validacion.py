"""Validación de los datos que declara el paciente antes de la consulta.

Cada dato termina en uno de tres estados:
  - válido:    se usa tal cual.
  - faltante:  vacío o "no sé". No es un error: el clasificador lo maneja y el
               resumen lo lista en "falta confirmar". Es mejor que adivinar.
  - error:     no es un número o está fuera de un rango posible. NO se usa:
               hay que volver a preguntarle al paciente (repregunta, paso 4c).
"""
NUMERICOS = {
    # campo: (etiqueta, unidad, mínimo, máximo)
    "temp": ("Temperatura", "°C", 34, 42),
    "spo2": ("Saturación de oxígeno (SpO₂)", "%", 70, 100),
    "fr": ("Frecuencia respiratoria", "rpm", 8, 60),
    "fc": ("Frecuencia cardíaca", "lpm", 30, 220),
}
SI_NO = {
    "tos_prod": "Tos con flema",
    "disnea": "Falta de aire",
    "pleur": "Dolor en el pecho al respirar",
    "epoc": "EPOC",
}
TEXTO = {"alergias": "Alergias a medicamentos"}  # no entran al modelo, pero el médico los necesita

NO_SABE = {"", "no sé", "no se", "ns", "no lo sé", "no lo se", "no pude", "no puedo"}


def _normalizar(valor) -> str:
    return "" if valor is None else str(valor).strip().lower()


def validar_numero(campo: str, valor) -> dict:
    etiqueta, unidad, lo, hi = NUMERICOS[campo]
    txt = _normalizar(valor)
    if txt in NO_SABE:
        return {"estado": "faltante", "valor": None}
    try:
        n = float(txt.replace(",", "."))
    except ValueError:
        return {"estado": "error", "valor": None,
                "mensaje": f"{etiqueta}: «{valor}» no es un número."}
    if not lo <= n <= hi:
        res = {"estado": "error", "valor": None,
               "mensaje": f"{etiqueta}: {valor} {unidad} está fuera de rango ({lo}–{hi} {unidad})."}
        # Error típico de tipeo: 3.76 en vez de 37.6.
        if campo == "temp" and lo <= n * 10 <= hi:
            res["sugerencia"] = round(n * 10, 1)
        return res
    return {"estado": "válido", "valor": n}


def validar_si_no(valor) -> dict:
    txt = _normalizar(valor)
    if txt in {"sí", "si", "s", "1", "true"}:
        return {"estado": "válido", "valor": 1}
    if txt in {"no", "n", "0", "false"}:
        return {"estado": "válido", "valor": 0}
    return {"estado": "faltante", "valor": None}


def validar_preconsulta(datos: dict, edad: int) -> dict:
    """Devuelve los valores para el modelo, los errores y los datos faltantes."""
    valores = {"edad": edad}
    errores, faltantes = [], []

    for campo, (etiqueta, *_rest) in NUMERICOS.items():
        r = validar_numero(campo, datos.get(campo))
        valores[campo] = r["valor"]
        if r["estado"] == "error":
            errores.append({**r, "campo": campo, "valor": datos.get(campo)})  # valor = lo que escribió
        elif r["estado"] == "faltante":
            faltantes.append({"campo": campo, "etiqueta": etiqueta})

    for campo, etiqueta in SI_NO.items():
        r = validar_si_no(datos.get(campo))
        valores[campo] = r["valor"]
        if r["estado"] == "faltante":
            faltantes.append({"campo": campo, "etiqueta": etiqueta})

    for campo, etiqueta in TEXTO.items():
        if _normalizar(datos.get(campo)) in NO_SABE:
            faltantes.append({"campo": campo, "etiqueta": etiqueta})

    return {"valores": valores, "errores": errores, "faltantes": faltantes}
