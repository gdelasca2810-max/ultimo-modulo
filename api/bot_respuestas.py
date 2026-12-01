"""Respuestas cortas del bot de Telegram, armadas por código (sin LLM) para las preguntas frecuentes.

Funciones puras: reciben las evaluaciones por zona ya calculadas (lista de dicts) y devuelven (texto HTML, botones).
Cada evaluación: zona, prob, base, mult, estado, loc200, sin45, loc500, prof70, actualizado (ISO o None).
"""
import re
import unicodedata
from datetime import datetime, timezone

# Palabras de un nombre de zona demasiado genéricas para identificarla por sí solas.
GENERICAS = {"central", "costa", "nueva", "del", "los", "las"}


def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", t)).strip()


def detectar_zonas(texto: str, nombres: list) -> list:
    """Zonas que el usuario nombra. Nombre completo de la zona -> esa zona. Si solo dice una palabra suelta
    compartida por varias («Chile», «Japón»), devuelve todas las candidatas para que elija (sin inventar alias)."""
    t = " " + normalizar(texto) + " "
    exactas = [n for n in nombres if f" {normalizar(n)} " in t]
    if exactas:
        return exactas
    palabras = set(normalizar(texto).split())
    candidatas = []
    for n in nombres:
        tokens = [w for w in normalizar(n).split() if len(w) >= 4 and w not in GENERICAS]
        if any(w in palabras or (len(w) >= 6 and any(p.startswith(w) for p in palabras)) for w in tokens):
            candidatas.append(n)
    return candidatas


RANKING = re.compile(
    r"\b(top ?\d?|ranking)\b|(mayor|mas|peor|maximo)\s+(riesgo|activ\w*|peligros\w*)|"
    r"(que|cual|cuales)\s+(zona|zonas)\b|zonas?\s+(mas|con mas|en alerta|elevad\w*)|como (esta|estan) (todo|las zonas)|resumen",
    re.I,
)
LISTA_ZONAS = re.compile(r"(que|cuales)\s+zonas?\s+(vigilas|monitoreas|tienes|cubres|hay)|lista de zonas|zonas (vigiladas|que vigilas)", re.I)
DETALLE = re.compile(r"detall|explic|analiz|por que|en que se basa|a fondo|completo|desglos", re.I)


ESTADO = re.compile(r"riesgo|activ|como esta|estado|nivel|probab|peligro|alerta|hoy|ahora|temblor|sismo|tranquil|normal|elevad", re.I)


def pregunta_estado(texto: str) -> bool:
    """¿Pregunta por el estado de la zona (ficha corta) y no por un concepto?"""
    n = normalizar(texto)
    return len(n) < 40 or bool(ESTADO.search(n))


def es_lista_zonas(texto: str) -> bool:
    return bool(LISTA_ZONAS.search(normalizar(texto)))


def es_ranking(texto: str) -> bool:
    n = normalizar(texto)
    return bool(RANKING.search(n)) and not LISTA_ZONAS.search(n)


def quiere_detalle(texto: str) -> bool:
    return bool(DETALLE.search(normalizar(texto)))


def _n(x: float, dec: int = 1) -> str:
    return f"{x:.{dec}f}".replace(".", ",")


def edad_datos(actualizado: str | None, ahora: datetime | None = None) -> str:
    if not actualizado:
        return "🕒 No sé cuándo se actualizaron estos datos."
    ahora = ahora or datetime.now(timezone.utc)
    try:
        t = datetime.fromisoformat(str(actualizado).replace("Z", "+00:00"))
    except ValueError:
        return "🕒 No sé cuándo se actualizaron estos datos."
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    horas = max(0.0, (ahora - t).total_seconds() / 3600)
    cuando = "hace menos de 1 h" if horas < 1 else (f"hace {int(horas)} h" if horas < 48 else f"hace {int(horas // 24)} días")
    extra = " Se refrescan cuando corre la vigilancia." if horas > 3 else ""
    return f"🕒 Datos de {cuando}.{extra}"


def _fecha_datos(evals: list) -> str | None:
    fechas = [e["actualizado"] for e in evals if e.get("actualizado")]
    return max(fechas) if fechas else None


def construir_ranking(evals: list, ahora: datetime | None = None, n: int = 3):
    """«¿Qué zona tiene más riesgo ahora?» = la que más se aleja de SU normal con actividad real, no la de mayor
    probabilidad absoluta (que es alta por naturaleza en algunas zonas aunque hoy estén tranquilas)."""
    if not evals:
        return "No tengo datos de las zonas ahora mismo. Inténtalo en unos minutos.", None
    en_alerta = sorted((e for e in evals if e["estado"].startswith("🔴")), key=lambda e: e["mult"], reverse=True)
    por_mult = sorted(evals, key=lambda e: (e["mult"], e["sin45"], e["loc200"]), reverse=True)
    if en_alerta:
        cab = f"🔴 <b>{len(en_alerta)} zona(s) en alerta ahora:</b>"
        mostrar = en_alerta[:5]
    elif por_mult[0]["mult"] >= 1.3:
        cab = "🟡 <b>Ninguna zona está en alerta; estas tienen más actividad de lo normal:</b>"
        mostrar = [e for e in por_mult if e["mult"] >= 1.3][:n]  # solo las realmente elevadas
    else:
        cab = "🟢 <b>Ahora mismo todas las zonas están dentro de lo habitual.</b>\nLas más altas respecto a su normal:"
        mostrar = por_mult[:n]
    lineas = [cab]
    for i, e in enumerate(mostrar, 1):
        lineas.append(f"{i}. <b>{e['zona']}</b> — {_n(e['mult'])}× lo normal · {_n(e['prob'] * 100)} % "
                      f"(normal {_n(e['base'] * 100)} %) · {e['loc200']} sismo(s) a ≤300 km")
    mayor = max(evals, key=lambda e: e["prob"])
    if mayor["zona"] not in {e["zona"] for e in mostrar}:
        lineas.append(f"\nℹ️ Por su naturaleza, la de mayor probabilidad de base es <b>{mayor['zona']}</b> "
                      f"({_n(mayor['prob'] * 100)} %), pero hoy está en {_n(mayor['mult'])}× su nivel habitual.")
    lineas.append("\n" + edad_datos(_fecha_datos(evals), ahora))
    botones = [[{"text": f"Detalle: {e['zona']}", "callback_data": f"det:{e['zona']}"[:64]}] for e in mostrar[:3]]
    return "\n".join(lineas), botones


def construir_zona_breve(e: dict, ahora: datetime | None = None):
    texto = (
        f"📍 <b>{e['zona']}</b> — {e['estado']}\n"
        f"⚠️ M6,5+ en 7 días: <b>{_n(e['prob'] * 100, 2)} %</b> (normal {_n(e['base'] * 100, 2)} %) → {_n(e['mult'], 2)}×\n"
        f"🔎 Últimas 96 h: {e['loc200']} sismos a ≤300 km · {e['loc500']} a ≤500 km · {e['prof70']} de profundidad intermedia\n"
        + edad_datos(e.get("actualizado"), ahora)
    )
    botones = [[{"text": "Ver detalle", "callback_data": f"det:{e['zona']}"[:64]},
                {"text": "Top de hoy", "callback_data": "top"}]]
    return texto, botones


def construir_ayuda() -> str:
    return ("🤖 <b>Qué puedes preguntarme</b>\n"
            "• <b>/riesgo</b> — qué zonas están más elevadas ahora\n"
            "• <b>/zona Chile</b> (o el nombre de una zona) — su estado en 3 líneas\n"
            "• <b>/zonas</b> — lista de zonas que vigilo\n"
            "• «¿Cuál fue el último terremoto en mi país?» o «Los 3 últimos en Italia» — con mapa\n"
            "• «¿Hace cuánto no hay un terremoto en Chile?»\n"
            "• <b>/seguridad</b> — qué hacer antes, durante y después de un sismo\n"
            "• <b>/pais</b> — elige o cambia «mi país»\n"
            "• «¿Hubo un sismo fuerte ayer?» — sismos pasados (M4,5+)\n"
            "• «Mira las 96 h antes de ese sismo» — si se habría activado la alerta\n"
            "• <b>/olvidar</b> — borro lo que recuerdo de esta conversación")


def construir_lista_zonas(nombres: list) -> str:
    return "📍 <b>Zonas que vigilo:</b>\n" + "\n".join(f"• {n}" for n in sorted(nombres))


def construir_ambiguo(candidatas: list):
    texto = "¿A cuál de estas zonas te refieres?"
    botones = [[{"text": z, "callback_data": f"zona:{z}"[:64]}] for z in candidatas[:6]]
    return texto, botones
