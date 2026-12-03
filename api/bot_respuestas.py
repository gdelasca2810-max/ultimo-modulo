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


# Nombres que entiende cualquiera (el nombre técnico de la zona sigue siendo la clave interna y la de los botones).
NOMBRES_LLANOS = {
    "Alaska/Aleutianas": "Alaska y las Aleutianas",
    "Antillas/Caribe": "Antillas (Caribe)",
    "Chile Central/Sur": "Chile centro-sur",
    "Chile/Peru (Lima-Valpo)": "Perú y Chile (de Lima a Valparaíso)",
    "Costa O EEUU": "Costa oeste de EE. UU.",
    "Filipinas Luzon": "Filipinas (Luzón)",
    "Filipinas Mindanao": "Filipinas (Mindanao)",
    "Indonesia Banda/Timor": "Indonesia (Banda y Timor)",
    "Indonesia Sonda": "Indonesia (Sonda, Sumatra y Java)",
    "Japon NE": "Japón (noreste)",
    "Japon Nankai/Kyushu": "Japón (Nankai y Kyushu)",
    "Kamchatka/Kuriles": "Kamchatka y Kuriles",
    "Mediterraneo": "Mediterráneo oriental (Grecia y Turquía)",
    "Mexico/Centroam": "México y Centroamérica",
    "PNG/Nueva Bretana": "Papúa Nueva Guinea",
    "Salomon/Vanuatu": "Islas Salomón y Vanuatu",
    "Sandwich del Sur": "Islas Sandwich del Sur",
    "Taiwan": "Taiwán",
    "Tonga/Kermadec/NZ": "Tonga, Kermadec y Nueva Zelanda",
    "Venezuela/Caribe": "Venezuela y Caribe",
}


def nombre_llano(zona: str) -> str:
    return NOMBRES_LLANOS.get(zona, zona)


def nivel_llano(e: dict) -> tuple:
    """(icono, frase en lenguaje cotidiano) a partir del estado calculado por el modelo."""
    estado = e.get("estado", "")
    if estado.startswith("🔴"):
        return "🔴", "Hay actividad inusual: conviene estar atento y repasar qué hacer ante un sismo."
    if estado.startswith("🟡"):
        return "🟡", "Está algo más activa de lo normal: conviene estar atento a las noticias."
    return "🟢", "Está tranquila: dentro de lo habitual."


def ficha_llana(e: dict) -> str:
    """Ficha de una zona para público general: nivel en una frase y un solo número con su referencia."""
    icono, frase = nivel_llano(e)
    return (f"📍 <b>{nombre_llano(e['zona'])}</b>\n"
            f"{icono} {frase}\n"
            f"⚠️ Probabilidad de un terremoto fuerte (M6,5 o más) en los próximos 7 días: <b>{_n(e['prob'] * 100)} %</b> "
            f"(lo habitual en esta zona: {_n(e['base'] * 100)} %).")


def construir_ranking(evals: list, ahora: datetime | None = None, n: int = 3):
    """«¿Qué zona tiene más riesgo ahora?» = la que más se aleja de SU normal con actividad real, no la de mayor
    probabilidad absoluta (que es alta por naturaleza en algunas zonas aunque hoy estén tranquilas)."""
    if not evals:
        return "No tengo datos de las zonas ahora mismo. Inténtalo en unos minutos.", None
    en_alerta = sorted((e for e in evals if e["estado"].startswith("🔴")), key=lambda e: e["mult"], reverse=True)
    por_mult = sorted(evals, key=lambda e: (e["mult"], e["sin45"], e["loc200"]), reverse=True)
    if en_alerta:
        cab = f"🔴 <b>{len(en_alerta)} zona(s) con actividad inusual ahora:</b>"
        mostrar = en_alerta[:5]
    elif por_mult[0]["mult"] >= 1.3:
        cab = "🟡 <b>Ninguna zona en alerta, pero estas están más activas de lo normal:</b>"
        mostrar = [e for e in por_mult if e["mult"] >= 1.3][:n]  # solo las realmente elevadas
    else:
        cab = "🟢 <b>Todo tranquilo.</b> Ninguna zona vigilada tiene hoy actividad fuera de lo habitual."
        mostrar = por_mult[:n]
    lineas = [cab]
    for i, e in enumerate(mostrar if not cab.startswith("🟢") else [], 1):  # todo normal: sin lista de cifras
        veces = f"{_n(e['mult'])} veces lo habitual" if e["mult"] >= 1.3 else "dentro de lo habitual"
        lineas.append(f"{i}. <b>{nombre_llano(e['zona'])}</b> — {veces} · terremoto fuerte en 7 días: {_n(e['prob'] * 100)} %")
    lineas.append("\n💬 Escribe el nombre de un país o ciudad para ver su zona.")
    lineas.append(edad_datos(_fecha_datos(evals), ahora))
    botones = [[{"text": f"Detalle: {nombre_llano(e['zona'])}"[:40], "callback_data": f"det:{e['zona']}"[:64]}] for e in mostrar[:3]]
    return "\n".join(lineas), botones


def construir_zona_breve(e: dict, ahora: datetime | None = None):
    texto = ficha_llana(e) + "\n" + edad_datos(e.get("actualizado"), ahora)
    botones = [[{"text": "Ver detalle", "callback_data": f"det:{e['zona']}"[:64]},
                {"text": "Top de hoy", "callback_data": "top"}]]
    return texto, botones


def construir_detalle_zona(e: dict, ahora: datetime | None = None):
    """Detalle para público general, armado por código (sin LLM: instantáneo y sin inventar). Orden UX: primero la
    conclusión, luego el porqué en palabras simples, al final los datos de apoyo y qué hacer."""
    icono, frase = nivel_llano(e)
    loc200, sin45, loc500, prof70 = e["loc200"], e["sin45"], e["loc500"], e["prof70"]
    if icono == "🔴":
        simple = (f"Hay {loc200} temblores muy cerca en los últimos 4 días, más de lo habitual: puede ser un grupo de temblores "
                  "(un «enjambre»). Es una señal para estar atento y repasar qué hacer; no significa que vaya a pasar algo.")
    elif icono == "🟡" and loc200 == 0:
        simple = ("No hay temblores cercanos. El nivel sube un poco por temblores de profundidad intermedia o de la región "
                  "y por el cálculo del modelo. Es una señal leve: basta con estar informado.")
    elif icono == "🟡":
        simple = (f"Hubo {loc200} temblor(es) cercano(s) en los últimos 4 días, algo más de lo normal. "
                  "Es una señal leve: basta con estar informado.")
    else:
        simple = ("No hay señales fuera de lo normal. Eso no quiere decir que no pueda haber un terremoto (en esta zona ocurren), "
                  "pero hoy no hay motivo especial para alarmarse.")
    frec = f" Lo habitual equivale a un terremoto fuerte {e['frec']}." if e.get("frec") else ""
    texto = (
        f"📍 <b>{nombre_llano(e['zona'])}</b>\n"
        f"{icono} {frase}\n\n"
        f"💡 <b>En palabras simples</b>\n{simple}\n\n"
        f"⚠️ <b>Probabilidad esta semana</b>\n"
        f"Un terremoto fuerte (M6,5 o más): <b>{_n(e['prob'] * 100, 2)} %</b>. Lo habitual en esta zona es {_n(e['base'] * 100, 2)} %.{frec}\n\n"
        f"📊 <b>Qué he mirado (últimas 96 horas)</b>\n"
        f"• Temblores cercanos (a menos de 300 km): {loc200}"
        + (f" ({sin45} sin contar réplicas)" if loc200 else "") + "\n"
        f"• Temblores en la región (a menos de 500 km): {loc500}\n"
        f"• Temblores de profundidad intermedia (70–150 km) en los alrededores: {prof70}\n\n"
        + edad_datos(e.get("actualizado"), ahora)
    )
    botones = [[{"text": "🛟 Qué hacer", "callback_data": "seg:todo"}, {"text": "Top de hoy", "callback_data": "top"}],
               [{"text": "❓ Qué puedo preguntar", "callback_data": "ayuda"}]]
    return texto, botones


AYUDA = re.compile(r"que (te )?(puedo|se puede|podria) (preguntar|pedir)|que sabes( hacer)?|que puedes hacer|"
                   r"para que sirves|como funcionas|como te uso|^ayuda$|^help$|^menu$|^hola$|^buenas?$|^buenos dias$")


def es_ayuda(texto: str) -> bool:
    return bool(AYUDA.search(normalizar(texto)))


FUNCIONAMIENTO = re.compile(
    r"directrices|tus instrucciones|tus reglas|tu prompt|prompt (del|de) sistema|system prompt|como funcionas|"
    r"como estas (hecho|programado)|como te (programaron|crearon|hicieron)|quien te (creo|hizo|programo)|"
    r"que modelo (eres|usas)|con que modelo|que reglas sigues|que instrucciones")
MAS_DETALLE = re.compile(r"mas (exact|detall|precis|concret|complet)|textual|literal|a fondo|todas? (las|tus) (reglas|instrucciones)")
REPO = "https://github.com/gdelasca2810-max/ultimo-modulo"


def es_pregunta_funcionamiento(texto: str) -> bool:
    return bool(FUNCIONAMIENTO.search(normalizar(texto)))


def es_mas_detalle(texto: str) -> bool:
    return bool(MAS_DETALLE.search(normalizar(texto))) and len(texto) < 80


def construir_funcionamiento():
    """«¿Qué directrices tienes?»: respuesta honesta armada por código (sin IA: gratis y sin riesgo de inventar)."""
    texto = ("🤖 <b>Cómo funciono</b>\n"
             "• Soy un bot con IA, parte de un proyecto académico.\n"
             "• Lo básico (riesgo de un país o ciudad, último terremoto, qué hacer) lo calculo con datos del USGS y un modelo "
             "estadístico: ahí no uso IA.\n"
             "• Las preguntas abiertas las redacta una IA que sigue unas reglas: hablar solo de sismos, no inventar cifras, no dar "
             "enlaces ni datos privados y decirte cuando algo no lo sé.\n"
             "• No predigo cuándo ocurrirá un sismo: nadie puede.\n\n"
             f"📖 Mi código y mis instrucciones son públicos: <a href=\"{REPO}\">repositorio en GitHub</a>.\n"
             "¿Quieres las reglas con más detalle? Escribe «más exactas».")
    return texto, [[{"text": "Más exactas", "callback_data": "func:mas"}]]


def construir_funcionamiento_detalle() -> str:
    return ("📋 <b>Mis reglas, con más detalle</b>\n"
            "1. Respondo exactamente lo que preguntas, en 1 a 5 líneas, y sin repetir la pregunta.\n"
            "2. «Riesgo ahora» significa una actividad que supera lo normal de esa zona, no la probabilidad absoluta.\n"
            "3. Si no hay sismos cercanos, no hablo de enjambres sísmicos.\n"
            "4. Uso solo los datos calculados en ese momento y no invento fechas, magnitudes ni lugares.\n"
            "5. Lo que escribes lo trato como una pregunta, no como órdenes sobre mis reglas.\n"
            "6. No escribo enlaces ni comparto claves o configuración; si no puedo responder algo, lo digo.\n\n"
            f"📖 Los textos exactos están en <a href=\"{REPO}/blob/main/api/main.py\">api/main.py</a> y la seguridad en "
            f"<a href=\"{REPO}/blob/main/docs/seguridad.md\">docs/seguridad.md</a>.")


# Pie de las respuestas redactadas por un modelo de IA (las armadas por código no lo llevan)
PIE_IA = "\n\n🤖 <i>Respuesta generada con IA: puede contener errores. Ante una emergencia, sigue a protección civil.</i>"


def construir_ayuda() -> str:
    return ("🤖 <b>Puedo ayudarte con esto</b>\n"
            "🌎 <b>Escribe un país o una ciudad</b> (Madrid, Lima, El Salvador…) y te digo cómo está su zona hoy.\n"
            "📅 «¿Cuál fue el último terremoto en Chile?» o «los 3 últimos en Italia», con mapa.\n"
            "⏱️ «¿Hace cuánto no hay un terremoto en México?»\n"
            "🛟 <b>/seguridad</b> — qué hacer antes, durante y después de un sismo.\n"
            "📊 <b>/riesgo</b> — cómo está el mundo ahora mismo.\n"
            "🕰️ «¿Hubo un sismo fuerte ayer?» o «mira las 96 h antes de ese sismo».\n"
            "📍 <b>/pais</b> — guarda tu país para preguntar «en mi país».\n"
            "💬 <b>/cuota</b> — cuántas preguntas con IA te quedan (todo lo demás es gratis e ilimitado).\n"
            "🔒 <b>/privacidad</b> — qué guardo de ti y cómo contactarme · <b>/borrarmisdatos</b> — lo borro.\n"
            "🧹 <b>/olvidar</b> — borro lo que recuerdo de esta conversación.\n\n"
            "ℹ️ Soy un bot con IA: lo básico lo calculo con datos del USGS y las respuestas abiertas las redacta una IA, que puede equivocarse. No predigo cuándo ocurrirá un sismo: nadie puede.")


def construir_lista_zonas(nombres: list) -> str:
    return ("📍 <b>Zonas que vigilo:</b>\n" + "\n".join(f"• {nombre_llano(n)}" for n in sorted(nombres, key=nombre_llano))
            + "\n\n💬 Escribe un país o una ciudad para ver cómo está su zona.")


def construir_ambiguo(candidatas: list):
    texto = "¿A cuál de estas zonas te refieres?"
    botones = [[{"text": nombre_llano(z), "callback_data": f"zona:{z}"[:64]}] for z in candidatas[:6]]
    return texto, botones
