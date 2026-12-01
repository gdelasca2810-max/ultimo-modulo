"""Preguntas por país del bot de Telegram, resueltas por código (sin LLM) con USGS en vivo.

Cubre: «último(s) terremoto(s) en X», «hace cuánto no hay un terremoto en X» y «qué hacer antes/durante/después».
«Terremoto» = sismo con magnitud >= umbral del país (config/paises.json). «Sismo/temblor» = M4,5+ (lo que cubre USGS).
"""
import html
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

try:  # Render importa como paquete (`api.main`); los tests importan los módulos sueltos
    from .bot_respuestas import ficha_llana, nombre_llano, normalizar
except ImportError:
    from bot_respuestas import ficha_llana, nombre_llano, normalizar

RAIZ = Path(__file__).resolve().parent.parent
USGS_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
UMBRAL_SISMO = 4.5  # USGS solo es completo desde ~M4,5 fuera de EE. UU.
MAX_N = 10

with open(RAIZ / "config" / "paises.json", encoding="utf-8") as _f:
    _CFG = json.load(_f)
PAISES: dict = _CFG["paises"]
UMBRAL_GLOBAL: float = _CFG["umbral_global"]
# Alias más largos primero: «estados unidos» debe ganar a «unidos».
_ALIAS = sorted(((a, k) for k, p in PAISES.items() for a in {normalizar(x) for x in p["alias"] + p.get("ciudades", []) + [p["nombre"]]}),
                key=lambda x: -len(x[0]))

PAISES_POPULARES = ["mundo", "chile", "mexico", "peru", "colombia", "argentina", "ecuador", "espana", "italia",
                    "japon", "estados_unidos", "turquia"]

NUMEROS = {"un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
           "ocho": 8, "nueve": 9, "diez": 10}
_NUM = r"(\d+|" + "|".join(NUMEROS) + r")"
TEMA = r"(terremoto|sismo|temblor)"

RE_SEGURIDAD = re.compile(
    r"que (hacer|debo|deberia|hago|cosas|tener)|tener en cuenta|como (prepar|actuar|protej|reaccion)|"
    r"recomendacion|consejo|medidas|protocolo|plan de emergencia|mochila de emergencia", re.I)
RE_HACE_CUANTO = re.compile(r"hace cuanto|cuanto tiempo (hace|lleva|ha pasado|sin)|desde cuando|cuando fue el ultimo", re.I)
RE_ULTIMOS = re.compile(r"ultim[oa]s?\b")
RE_VENTANA = re.compile(r"ultim[oa]s? (mes|ano|semana|dia|hora)")
RE_VICTIMAS = re.compile(r"fallecid|muert|victim|herid|damnific|danos|destrozos|cuantas personas")
# Parte «extra» de la pregunta que USGS no contiene (víctimas, daños, tsunami, réplicas…): la responde el LLM con búsqueda web.
RE_EXTRA = re.compile(r"fallecid|muert|victim|herid|damnific|danos|destrozos|cuantas personas|tsunami|replica|consecuencia|que paso|como fue|causo|evacu|colaps|derrumb")
RE_RIESGO = re.compile(r"riesgo|probabilidad|peligro|amenaza|es seguro")
RE_PASADO = re.compile(r"\bhubo\b|\bayer\b|\banoche\b|historic|\b(19|20)\d{2}\b|ano pasado|mes pasado|semana pasada|ocurrio|sucedio")
RE_PLAZO_LARGO = re.compile(r"proximo ano|proximos? \d* ?(mes|meses|ano|anos)|este ano|siguiente ano|largo plazo|a futuro|proximo mes|en un ano|durante el ano")
RE_MI_PAIS = re.compile(r"\b(mi pais|mi region|mi zona|mi ciudad|donde vivo|donde estoy|por aqui|aqui)\b")
RE_MAG = re.compile(r"\b([4-9](?:[.,]\d)?)\s*(?:\+|o m[aá]s|grados)|(?:mayor(?:es)?\s+(?:a|de|que)|magnitud|de magnitud)\s*([4-9](?:[.,]\d)?)")
RE_FASE = {"antes": re.compile(r"\bantes\b|prepar|previo|prevenc|mochila"),
           "durante": re.compile(r"\bdurante\b|mientras|en el momento|cuando tiembla|cuando ocurre"),
           "despues": re.compile(r"\bdespues\b|luego de|posterior|tras el")}
TITULOS_FASE = {"antes": "Antes del temblor", "durante": "Durante el temblor", "despues": "Después del temblor"}


# ───────────────────────── país ─────────────────────────

def detectar_pais(texto: str) -> str | None:
    t = " " + normalizar(texto) + " "
    for alias, clave in _ALIAS:
        if f" {alias} " in t:
            return clave
    return None


def umbral_terremoto(clave: str) -> float:
    return float(PAISES.get(clave, {}).get("umbral", UMBRAL_GLOBAL))


def etiqueta(clave: str) -> str:
    p = PAISES[clave]
    return f"{p['bandera']} {p['nombre']}"


# ───────────────────────── intención ─────────────────────────

def _numero(t: str, plural: bool) -> int:
    m = re.search(rf"\b{_NUM}\s+ultim[oa]s?\b|ultim[oa]s?\s+{_NUM}\b", t)
    if m:
        v = next(g for g in m.groups() if g)
        n = int(v) if v.isdigit() else NUMEROS[v]
        return max(1, min(n, MAX_N))
    return 3 if plural else 1


def detectar_intencion(texto: str) -> dict | None:
    """None si no es una pregunta de este módulo. Si lo es: {tipo, n, terremoto, mag, pais, mi_pais, fase}."""
    t = normalizar(texto)
    if len(t) > 220:
        return None
    tema = re.search(TEMA, t)
    pais = detectar_pais(texto)
    mi_pais = bool(RE_MI_PAIS.search(t))
    mag = None
    m = RE_MAG.search(texto.lower())  # sobre el texto original: normalizar() quita el «+»
    if m:
        mag = float((m.group(1) or m.group(2)).replace(",", "."))
    base = {"n": 1, "terremoto": bool(tema and tema.group(1) == "terremoto"), "mag": mag, "pais": pais,
            "mi_pais": mi_pais, "fase": None, "victimas": bool(RE_VICTIMAS.search(t)), "extra": bool(RE_EXTRA.search(t)), "texto": texto}

    if (RE_SEGURIDAD.search(t) and (tema or any(r.search(t) for r in RE_FASE.values()))) and not re.search(r"\bhubo\b", t):
        fases = [f for f, r in RE_FASE.items() if r.search(t)]
        return {**base, "tipo": "seguridad", "fase": fases or ["antes", "durante", "despues"]}
    if tema and RE_HACE_CUANTO.search(t):
        return {**base, "tipo": "hace_cuanto"}
    if tema and RE_ULTIMOS.search(t) and not RE_VENTANA.search(t) and not re.search(r"\b(19|20)\d{2}\b", t):
        plural = bool(re.search(r"ultimos|ultimas", t)) or bool(re.search(rf"{_NUM}\s+(terremoto|sismo|temblor)s", t))
        return {**base, "tipo": "ultimos", "n": _numero(t, plural)}
    largo = bool(RE_PLAZO_LARGO.search(t))
    if RE_RIESGO.search(t) and not RE_PASADO.search(t) and ((pais and pais != "mundo") or mi_pais or largo):
        return {**base, "tipo": "riesgo", "largo": largo}
    if pais and pais != "mundo" and _solo_lugar(t, pais):
        return {**base, "tipo": "riesgo", "largo": False, "solo_lugar": True}  # «Madrid» a secas = cómo está su zona
    return None


_RELLENO = {"y", "en", "de", "la", "el", "los", "las", "hola", "para", "por", "sobre", "mi", "que", "tal", "como", "esta", "estoy", "vivo", "soy"}


def _solo_lugar(t: str, clave: str) -> bool:
    """¿El mensaje es solo un país/ciudad (con relleno tipo «y en», «hola»)?"""
    p = PAISES[clave]
    resto = " " + t + " "
    for alias in sorted({normalizar(x) for x in p["alias"] + p.get("ciudades", []) + [p["nombre"]]}, key=len, reverse=True):
        resto = resto.replace(f" {alias} ", " ")
    palabras = [w for w in resto.split() if w not in _RELLENO]
    return not palabras and len(t.split()) <= 5


# ───────────────────────── USGS ─────────────────────────

def consultar_usgs(clave: str, n: int, min_mag: float, desde: str | None = None) -> list:
    """Eventos más recientes (orden por fecha) del país con magnitud >= min_mag."""
    patrones = [re.compile(x, re.I) for x in PAISES[clave].get("lugar", [])]
    # Con filtro por nombre se piden más eventos: la caja puede traer sismos de países vecinos que se descartan.
    params = {"format": "geojson", "orderby": "time", "limit": 300 if patrones else n, "minmagnitude": min_mag}
    # Sin starttime USGS solo mira los últimos 30 días: aquí queremos «los últimos N» de toda la historia.
    params["starttime"] = desde or ("1900-01-01" if min_mag >= 6.0 else "1973-01-01")
    caja = PAISES[clave]["caja"]
    if caja:
        params.update(minlatitude=caja[0], maxlatitude=caja[1], minlongitude=caja[2], maxlongitude=caja[3])
    r = requests.get(USGS_URL, params=params, timeout=25)
    r.raise_for_status()
    filas = []
    for ev in r.json().get("features", []):
        p = ev.get("properties") or {}
        c = (ev.get("geometry") or {}).get("coordinates") or [None, None, None]
        if p.get("mag") is None or p.get("time") is None:
            continue
        if patrones and not any(x.search(p.get("place") or "") for x in patrones):
            continue
        filas.append({"mag": p["mag"], "lugar": p.get("place") or "", "lon": c[0], "lat": c[1], "prof": c[2],
                      "alert": p.get("alert"), "url": p.get("url"),
                      "fecha": datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=p["time"])})  # sirve también antes de 1970
    return filas[:n]


# ───────────────────────── formato ─────────────────────────

def _n(x: float, dec: int = 1) -> str:
    return f"{x:.{dec}f}".replace(".", ",")


_DIRS = {"N": "norte", "NNE": "nornoreste", "NE": "noreste", "ENE": "estenoreste", "E": "este", "ESE": "estesureste",
         "SE": "sureste", "SSE": "sursureste", "S": "sur", "SSW": "sursuroeste", "SW": "suroeste", "WSW": "oestesuroeste",
         "W": "oeste", "WNW": "oestenoroeste", "NW": "noroeste", "NNW": "nornoroeste"}


def lugar_legible(lugar: str) -> str:
    """«12 km SW of Norcia, Italy» -> «a 12 km al suroeste de Norcia, Italy»."""
    m = re.match(r"^(\d+(?:\.\d+)?) km ([NSEW]{1,3}) of (.+)$", lugar or "")
    if m and m.group(2) in _DIRS:
        return f"a {m.group(1)} km al {_DIRS[m.group(2)]} de {m.group(3)}"
    return lugar or "lugar sin nombre"


def hace_cuanto(f: datetime, ahora: datetime | None = None) -> str:
    ahora = ahora or datetime.now(timezone.utc)
    seg = max(0.0, (ahora - f).total_seconds())
    horas, dias = seg / 3600, seg / 86400
    if horas < 1:
        return "hace menos de 1 h"
    if horas < 48:
        return f"hace {int(horas)} h"
    if dias < 60:
        return f"hace {int(dias)} días"
    meses = int(dias / 30.44)
    if meses < 24:
        return f"hace {meses} meses"
    anios, resto = divmod(meses, 12)
    return f"hace {anios} años" + (f" y {resto} {'mes' if resto == 1 else 'meses'}" if resto else "")


def _icono(mag: float) -> str:
    return "🔴" if mag >= 7 else "🟠" if mag >= 6 else "🟡" if mag >= 5 else "⚪"


def tarjeta(s: dict, ahora: datetime | None = None) -> str:
    mapa = f"https://www.google.com/maps?q={s['lat']},{s['lon']}" if s.get("lat") is not None else ""
    prof = f" · prof. {s['prof']:.0f} km" if s.get("prof") is not None else ""
    enlace = f' · <a href="{mapa}">ver mapa</a>' if mapa else ""
    return (f"{_icono(s['mag'])} <b>M{_n(s['mag'])}</b> · {hace_cuanto(s['fecha'], ahora)}\n"
            f"📍 {html.escape(lugar_legible(s['lugar']))}\n"
            f"🗓️ {s['fecha']:%d-%m-%Y %H:%M} UTC{prof}{enlace}")


def _def_umbral(clave: str, intencion: dict) -> tuple[float, str]:
    """(magnitud mínima, texto que aclara qué se entiende por «terremoto»)."""
    if intencion.get("mag"):
        m = intencion["mag"]
        return m, f"Mostrando sismos de M{_n(m)} o más."
    if intencion.get("terremoto"):
        u = umbral_terremoto(clave)
        return u, f"Aquí «terremoto» = M{_n(u)}+ en {PAISES[clave]['nombre']}. Di «sismos» o «de 5+» para incluir más pequeños."
    return UMBRAL_SISMO, f"Mostrando sismos desde M{_n(UMBRAL_SISMO)} (los que cubre USGS). Di «terremotos» para ver solo los fuertes."


# ───────────────────────── respuestas ─────────────────────────

def pedir_pais():
    filas, fila = [], []
    for k in PAISES_POPULARES:
        fila.append({"text": etiqueta(k), "callback_data": f"pais:{k}"})
        if len(fila) == 2:
            filas.append(fila)
            fila = []
    if fila:
        filas.append(fila)
    return ("🌎 ¿De qué país quieres saberlo? Elige uno o escríbeme el nombre. "
            "Lo recordaré para la próxima (cámbialo con /pais)."), filas


def _botones_pais(clave: str, n: int) -> list:
    return [[{"text": "Ver más", "callback_data": f"ult:{clave}:{min(n + 3, MAX_N)}"},
             {"text": "⏱️ Hace cuánto", "callback_data": f"hc:{clave}"}],
            [{"text": "🛟 Qué hacer", "callback_data": "seg:todo"},
             {"text": "🌎 Otro país", "callback_data": "paismenu"}]]


PAGER = {"green": "🟢 verde: víctimas y daños importantes improbables",
         "yellow": "🟡 amarilla: se estiman algunas víctimas (menos de 100) y daños localizados",
         "orange": "🟠 naranja: se estiman cientos de víctimas y daños significativos",
         "red": "🔴 roja: se estiman más de 1000 víctimas y daños masivos"}


def nota_victimas(s: dict) -> str:
    """USGS no publica fallecidos confirmados: solo la estimación PAGER (cuando existe) y el enlace a la ficha."""
    est = PAGER.get(s.get("alert") or "", "sin estimación PAGER para este evento")
    enlace = f' Más datos en la <a href="{s["url"]}">ficha de USGS</a>.' if s.get("url") else ""
    return ("\n\n🩺 <b>Víctimas:</b> USGS no registra fallecidos confirmados, así que no puedo darte una cifra fiable. "
            f"Estimación PAGER del evento: {est}.{enlace} "
            "Para cifras oficiales mira a protección civil o la prensa local.")


def bloque_extra(evento: dict, intencion: dict, extra_fn) -> str:
    """Responde lo que USGS no sabe (víctimas, daños…) con búsqueda web; si no hay respuesta fiable, nota de víctimas."""
    if not intencion.get("extra"):
        return ""
    texto = None
    if extra_fn:
        try:
            texto = extra_fn(intencion.get("texto", ""), descripcion_evento(evento))
        except Exception as e:
            print(f"[extra] {type(e).__name__}: {e}", flush=True)
    if texto:
        return "\n\n🔎 <b>Información adicional (de la web, verifícala en fuentes oficiales):</b>\n" + texto
    return nota_victimas(evento) if intencion.get("victimas") else ""


def descripcion_evento(s: dict) -> str:
    return (f"terremoto de magnitud {_n(s['mag'])} el {s['fecha']:%Y-%m-%d} (UTC), {lugar_legible(s['lugar'])}, "
            f"coordenadas {s['lat']}, {s['lon']}, profundidad {s['prof']} km")


def responder_ultimos(clave: str, n: int, intencion: dict, extra_fn=None):
    umbral, aviso = _def_umbral(clave, intencion)
    filas = consultar_usgs(clave, n, umbral)
    nombre = PAISES[clave]["nombre"]
    tema = "terremotos" if intencion.get("terremoto") and not intencion.get("mag") else "sismos"
    if not filas:
        return (f"{etiqueta(clave)}: no encontré {tema} de M{_n(umbral)}+ en el catálogo de USGS.\n{aviso}",
                _botones_pais(clave, n))
    cab = f"{PAISES[clave]['bandera']} <b>{'Último' if len(filas) == 1 else f'Últimos {len(filas)}'} "
    cab += f"{tema[:-1] if len(filas) == 1 else tema} en {html.escape(nombre)}</b> (M{_n(umbral)}+)"
    cuerpo = "\n\n".join(tarjeta(s) for s in filas)
    extra = bloque_extra(filas[0], intencion, extra_fn)
    return f"{cab}\n\n{cuerpo}{extra}\n\nℹ️ {aviso} Fuente: USGS.", _botones_pais(clave, len(filas))


def responder_hace_cuanto(clave: str, intencion: dict, extra_fn=None):
    umbral, aviso = _def_umbral(clave, intencion)
    inicio = "1900-01-01" if umbral >= 6.0 else "1973-01-01"
    filas = consultar_usgs(clave, 1, umbral, desde=inicio)
    nombre = html.escape(PAISES[clave]["nombre"])
    if not filas:
        return (f"{etiqueta(clave)}: no hay ningún sismo de M{_n(umbral)}+ en el catálogo de USGS desde {inicio[:4]}.\n"
                f"ℹ️ {aviso}"), _botones_pais(clave, 3)
    s = filas[0]
    cab = (f"⏱️ El último {'terremoto' if intencion.get('terremoto') and not intencion.get('mag') else 'sismo'} "
           f"de M{_n(umbral)}+ en {nombre} fue <b>{hace_cuanto(s['fecha'])}</b>.")
    extra = bloque_extra(s, intencion, extra_fn)
    return f"{cab}\n\n{tarjeta(s)}{extra}\n\nℹ️ {aviso} Fuente: USGS (catálogo desde {inicio[:4]}).", _botones_pais(clave, 3)


def _secciones_seguridad() -> dict:
    texto = (RAIZ / "rag" / "conocimiento" / "que_hacer.md").read_text(encoding="utf-8")
    sec = {}
    for trozo in re.split(r"^## ", texto, flags=re.M)[1:]:
        titulo, _, cuerpo = trozo.partition("\n")
        t = normalizar(titulo)
        clave = "durante" if "durante" in t else "despues" if "despues" in t else "antes" if ("antes" in t or "prepar" in t) else None
        if clave:
            sec[clave] = cuerpo.strip()
    return sec


def responder_seguridad(fases: list):
    sec = _secciones_seguridad()
    iconos = {"antes": "🎒", "durante": "⚠️", "despues": "✅"}
    partes = [f"{iconos[f]} <b>{TITULOS_FASE[f]}</b>\n{html.escape(sec[f])}" for f in fases if f in sec]
    if not partes:
        partes = ["Sigue las indicaciones de protección civil de tu país."]
    otras = [f for f in TITULOS_FASE if f not in fases]
    botones = [[{"text": TITULOS_FASE[f].replace(" del temblor", ""), "callback_data": f"seg:{f}"} for f in otras]] if otras else None
    return "\n\n".join(partes) + "\n\n📚 Fuente: base de conocimiento del proyecto.", botones


def construir_riesgo_pais(clave: str, evals: list, largo: bool):
    """Riesgo de un país = ficha de las zonas vigiladas que lo cubren (el modelo no se entrena por país)."""
    p = PAISES[clave]
    nombre = html.escape(p["nombre"])
    zonas = [e for e in evals if e["zona"] in p.get("zonas", [])]
    otros = [{"text": "📅 Últimos terremotos", "callback_data": f"ult:{clave}:3"},
             {"text": "🛟 Qué hacer", "callback_data": "seg:todo"}]
    if not zonas and p.get("zonas"):
        return ("No tengo ahora mismo los datos de esa zona. Inténtalo de nuevo en unos minutos.",
                [otros, [{"text": "🌎 Otro país", "callback_data": "paismenu"}]])
    if not zonas:
        botones = [otros, [{"text": "Cómo está el mundo hoy", "callback_data": "top"},
                           {"text": "🌎 Otro país", "callback_data": "paismenu"}]]
        return (f"{etiqueta(clave)}\n"
                f"Mi modelo de riesgo no tiene una zona que cubra {nombre}, así que prefiero no inventarte un número.\n"
                "Lo que sí puedo hacer: mostrarte sus últimos terremotos y explicarte qué hacer antes, durante y después de un sismo."), botones
    cab = (f"{p['bandera']} <b>{nombre}</b> está dentro de esta zona que vigilo:" if p.get("cobertura") == "total"
           else f"{p['bandera']} <b>{nombre}</b>: la parte que vigilo es esta zona:")
    cuerpo = "\n\n".join(ficha_llana(e) for e in zonas)
    nota = ""
    if largo:
        nota = ("\n\n🗓️ <b>Sobre «el próximo año»:</b> nadie puede predecir cuándo habrá un sismo, y mi modelo solo mira los "
                "próximos 7 días. Lo útil es estar preparado: puedo contarte qué hacer antes, durante y después.")
    botones = [[{"text": "Ver detalle", "callback_data": f"det:{zonas[0]['zona']}"[:64]}, otros[1]],
               [otros[0], {"text": "🌎 Otro país", "callback_data": "paismenu"}]]
    return f"{cab}\n\n{cuerpo}{nota}\n\nℹ️ Es el nivel de toda la zona, no de una ciudad concreta.", botones


def resolver(texto: str, pais_guardado: str | None, ultima_tipo: str = "", extra_fn=None, evals_fn=None):
    """Devuelve None (no es de este módulo) o dict {texto, botones, tipo, pedir_pais}.

    Comandos internos (los usan los botones): /ultimos <pais> [n], /hacecuanto <pais>, /seguridad [fase].
    `ultima_tipo`: tipo de la última respuesta del bot, para entender «¿y en Chile?».
    """
    cmd, _, arg = texto.strip().partition(" ")
    cmd = cmd.lower().split("@")[0]
    intencion = None
    if cmd == "/seguridad":
        fase = next((f for f, r in RE_FASE.items() if r.search(normalizar(arg))), None)
        return {"texto": None, "tipo": "seguridad", "pedir_pais": False,
                "resp": responder_seguridad([fase] if fase else ["antes", "durante", "despues"])}
    if cmd == "/ultimos":
        pais = detectar_pais(arg)
        m = re.search(r"\d+", arg.split()[-1] if arg.split() else "")
        intencion = {"tipo": "ultimos", "n": max(1, min(int(m.group()) if m else 3, MAX_N)), "terremoto": True, "mag": None,
                     "pais": pais, "mi_pais": False}
    elif cmd == "/hacecuanto":
        intencion = {"tipo": "hace_cuanto", "n": 1, "terremoto": True, "mag": None, "pais": detectar_pais(arg), "mi_pais": False}
    else:
        intencion = detectar_intencion(texto)
        if intencion and intencion.get("solo_lugar") and ultima_tipo in ("pais_ultimos", "pais_hace_cuanto"):
            intencion = None  # «¿y en Perú?» tras una consulta de sismos: repetir esa consulta con el país nuevo
        if not intencion and ultima_tipo.startswith("pais_") and len(texto) < 60 and detectar_pais(texto):
            intencion = {"tipo": ultima_tipo[5:], "n": 3 if ultima_tipo == "pais_ultimos" else 1, "terremoto": True,
                         "mag": None, "pais": detectar_pais(texto), "mi_pais": False}
    if not intencion:
        return None
    if intencion["tipo"] == "seguridad":
        return {"tipo": "seguridad", "pedir_pais": False, "resp": responder_seguridad(intencion["fase"])}
    clave = intencion["pais"] or (pais_guardado if (intencion["mi_pais"] or not intencion["pais"]) else None)
    if not clave or clave not in PAISES:
        return {"tipo": "pais_pregunta", "pedir_pais": True, "resp": pedir_pais()}
    try:
        if intencion["tipo"] == "riesgo":
            if clave == "mundo" or not evals_fn:
                return None  # «riesgo en el mundo» = ranking de zonas (flujo normal)
            resp = construir_riesgo_pais(clave, evals_fn(), intencion.get("largo", False))
        elif intencion["tipo"] == "ultimos":
            resp = responder_ultimos(clave, intencion["n"], intencion, extra_fn)
        else:
            resp = responder_hace_cuanto(clave, intencion, extra_fn)
    except Exception as e:
        print(f"[paises] {type(e).__name__}: {e}", flush=True)
        resp = ("⚠️ No pude consultar USGS ahora. Inténtalo de nuevo en un minuto.", _botones_pais(clave, 3))
    return {"tipo": f"pais_{intencion['tipo']}", "pedir_pais": False, "resp": resp}
