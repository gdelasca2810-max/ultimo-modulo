import csv
import difflib
import unicodedata
import hmac
import html
import io
import json
import os
import re
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
import joblib
import numpy as np
import requests
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, model_validator
from supabase import create_client

try:  # Render arranca con `uvicorn api.main:app` (paquete); los tests importan `main` suelto
    from .features_t3 import (HISTORIA_GK_DIAS, TRAMO_HISTORIA_DIAS, UMBRAL_MAINSHOCK_GK, W96, Catalogo,
                              cargar_zonas, features_vivas, inbox, replicas_incremental)
    from . import bot_respuestas as br
    from . import bot_paises as bp
    from . import cuotas as cu
    from . import saneo as sn
except ImportError:
    from features_t3 import (HISTORIA_GK_DIAS, TRAMO_HISTORIA_DIAS, UMBRAL_MAINSHOCK_GK, W96, Catalogo,
                             cargar_zonas, features_vivas, inbox, replicas_incremental)
    import bot_respuestas as br
    import bot_paises as bp
    import cuotas as cu
    import saneo as sn

app = FastAPI(title="API Riesgo Sísmico Relativo (USGS)")

NOMBRES_CAMPO = {
    "zona": "la zona",
    "loc200_n96_con": "«loc200_n96_con» (sismos cercanos, a ≤300 km)",
    "loc200_n96_sin45": "«loc200_n96_sin45» (enjambre: cercanos sin réplicas)",
    "loc500_n96_con": "«loc500_n96_con» (sismos a ≤500 km)",
    "lat_n96_prof70_150": "«lat_n96_prof70_150» (sismos profundos de 70 a 150 km)",
}


def _mensaje_claro(err: dict) -> str:
    """Traduce un error técnico de validación a una frase en español corriente."""
    loc = [str(p) for p in err.get("loc", []) if p != "body"]
    campo = NOMBRES_CAMPO.get(loc[0], f"«{loc[0]}»") if loc else "los datos"
    tipo = err.get("type", "")
    if tipo == "missing":
        return f"Falta {campo}. Es obligatorio."
    if tipo in ("greater_than_equal", "less_than_equal"):
        if tipo == "greater_than_equal":
            return f"{campo[0].upper() + campo[1:]} no puede ser negativo: es un conteo de sismos, así que debe ser 0 o más."
        return f"{campo[0].upper() + campo[1:]} es demasiado grande: el máximo admitido es {MAX_CONTEO_96H}."
    if tipo in ("int_parsing", "int_from_float", "int_type"):
        return f"{campo[0].upper() + campo[1:]} debe ser un número entero (0, 1, 2…), sin letras, decimales ni símbolos."
    if tipo in ("string_type", "string_too_short", "string_too_long"):
        return "La zona debe ser un texto de 1 a 80 caracteres (por ejemplo «Japon NE»)."
    if tipo == "value_error":
        return str(err.get("msg", "")).replace("Value error, ", "").replace("loc200_n96_sin45", "el enjambre (sin45)") \
            .replace("loc200_n96_con", "los cercanos (con)").replace("loc500_n96_con", "los de ≤500 km")
    if tipo in ("json_invalid", "model_attributes_type"):
        return "El formato enviado no es un JSON válido. Revisa las llaves, comillas y comas."
    return f"Dato no válido en {campo}."


@app.exception_handler(RequestValidationError)
async def error_de_validacion(_request: Request, exc: RequestValidationError):
    mensajes = list(dict.fromkeys(_mensaje_claro(e) for e in exc.errors()))
    return JSONResponse(status_code=422, content={"detail": " ".join(mensajes), "errores": mensajes})


@app.exception_handler(StarletteHTTPException)
async def error_http(_request: Request, exc: StarletteHTTPException):
    """Igual que el manejador por defecto, salvo el texto en inglés de FastAPI para un cuerpo ilegible."""
    detalle = exc.detail
    if detalle == "There was an error parsing the body":
        detalle = "No se pudo leer lo que enviaste. Envía un JSON válido en UTF-8 (revisa llaves, comillas y que no haya caracteres extraños)."
    elif exc.status_code == 404 and detalle == "Not Found":
        detalle = "Esa dirección no existe en esta API. Prueba /docs para ver las disponibles."
    elif exc.status_code == 405 and detalle == "Method Not Allowed":
        detalle = "Ese método no está permitido en esta dirección (por ejemplo, /predict se usa con POST, no abriéndola en el navegador)."
    return JSONResponse({"detail": detalle}, status_code=exc.status_code, headers=getattr(exc, "headers", None))


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# v8 = modelo regionalizado por régimen tectónico (M4,0, radio local 300 km y refuerzos)
# Si no está disponible v8, hace fallback automático a v7.
MODELO_NOMBRE_DEFECTO = "modelo_sismos_v8.joblib" if (Path(__file__).parent / "modelo_sismos_v8.joblib").exists() else "modelo_sismos_v7.joblib"
MODEL_PATH = Path(__file__).parent / os.getenv("MODELO_ARTEFACTO", MODELO_NOMBRE_DEFECTO)
artefacto = joblib.load(MODEL_PATH)
ZONAS_T3 = cargar_zonas()


ZONAS_COORDS = {
    "Alaska/Aleutianas": (54.0, -163.0),
    "Antillas/Caribe": (18.2, -66.5),
    "Chile Central/Sur": (-36.5, -73.0),
    "Chile/Peru (Lima-Valpo)": (-18.5, -70.5),
    "Costa O EEUU": (37.5, -122.0),
    "Filipinas Luzon": (15.5, 121.0),
    "Filipinas Mindanao": (7.0, 126.5),
    "Indonesia Banda/Timor": (-6.5, 129.0),
    "Indonesia Sonda": (-6.0, 105.0),
    "Japon Nankai/Kyushu": (32.5, 133.5),
    "Japon Tohoku/Hokkaido": (38.5, 142.0),
    "Kamchatka/Kuriles": (51.0, 158.0),
    "Mediterraneo Oriental": (36.5, 26.0),
    "Mexico Guerrero/Oaxaca": (16.5, -98.5),
    "Nueva Zelanda/Kermadec": (-34.0, 179.0),
    "Papua Nueva Guinea": (-5.5, 148.0),
    "Solomon/Vanuatu": (-11.0, 165.0),
    "Sumatra/Andaman": (2.5, 95.5),
    "Taiwan/Ryukyu": (24.0, 122.5),
    "Tonga/Fiji": (-20.0, -175.0),
    "Venezuela/Caribe": (10.5, -66.9),
}


MAX_CONTEO_96H = 2000  # tope físico muy holgado: la mayor réplica-cascada registrada en 96 h ronda los cientos


class ConsultaRiesgo(BaseModel):
    """Conteos de sismos en 96 h: enteros ≥ 0 y coherentes entre sí (rechaza lo imposible con 422)."""
    zona: str = Field(min_length=1, max_length=80)
    loc200_n96_con: int = Field(ge=0, le=MAX_CONTEO_96H)
    loc200_n96_sin45: int = Field(ge=0, le=MAX_CONTEO_96H)
    loc500_n96_con: int = Field(ge=0, le=MAX_CONTEO_96H)
    lat_n96_prof70_150: int = Field(ge=0, le=MAX_CONTEO_96H)

    @model_validator(mode="after")
    def _coherencia(self):
        # ≤300 km está contenido en ≤500 km (mismos filtros) y «sin réplicas» está contenido en «con».
        if self.loc200_n96_sin45 > self.loc200_n96_con:
            raise ValueError("loc200_n96_sin45 no puede ser mayor que loc200_n96_con (es un subconjunto)")
        if self.loc200_n96_con > self.loc500_n96_con:
            raise ValueError("loc200_n96_con no puede ser mayor que loc500_n96_con (≤300 km está dentro de ≤500 km)")
        return self


BASELINE_PATH = Path(__file__).parent / "baseline_tasa_zona.json"
VERSION_BASELINE = "baseline_tasa_zona"
try:
    baseline_zona = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    VERSION_BASELINE = baseline_zona.get("version", VERSION_BASELINE)
except (OSError, ValueError):
    baseline_zona = None  # el modo baseline responderá 503 en lugar de inventar tasas


def modo_baseline_activo() -> bool:
    """Modo explícito (MODO_PREDICCION=baseline_zona); por defecto se usa el modelo del artefacto.

    Se lee en cada llamada para poder activarlo/desactivarlo con una variable de entorno
    sin tocar el artefacto ni redeplegar código.
    """
    return os.getenv("MODO_PREDICCION", "modelo").strip().lower() in {"baseline_zona", "baseline"}


def _sin_tildes(texto: str) -> str:
    sin = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    return " ".join(sin.lower().split())


def resolver_zona(zona: str) -> str | None:
    """Nombre oficial de la zona, tolerando mayúsculas, tildes y espacios de más; None si no existe.

    Solo corrige la ESCRITURA («japón ne» → «Japon NE»). No hay alias geográficos: «Japon» sigue sin resolverse.
    Si la forma normalizada coincidiera con más de una zona, tampoco se resuelve.
    """
    tasas = artefacto["tasas_zona"]
    if zona in tasas:
        return zona
    buscada = _sin_tildes(zona)
    coincidencias = [z for z in tasas if _sin_tildes(z) == buscada]
    return coincidencias[0] if len(coincidencias) == 1 else None


def mensaje_zona_desconocida(zona: str) -> str:
    """Mensaje 404 útil: sugiere zonas parecidas y lista las válidas (sin repetir HTML/código del usuario)."""
    validas = sorted(artefacto["tasas_zona"])
    buscada = _sin_tildes(zona)
    sugeridas = [z for z in validas if buscada and (buscada in _sin_tildes(z) or _sin_tildes(z) in buscada)]
    for z in difflib.get_close_matches(zona, validas, n=3, cutoff=0.5):
        if z not in sugeridas:
            sugeridas.append(z)
    texto = "No reconocemos esa zona. "
    if sugeridas:
        texto += "¿Quisiste decir: " + " · ".join(f"«{z}»" for z in sugeridas[:5]) + "? "
    texto += "Zonas disponibles: " + ", ".join(f"«{z}»" for z in validas) + ". Escríbela exactamente así."
    return texto


@app.get("/zonas")
def listar_zonas():
    """Nombres exactos de las zonas que acepta /predict."""
    return {"zonas": sorted(artefacto["tasas_zona"])}


def calcular_prediccion(datos: ConsultaRiesgo):
    # No se sustituyen zonas por aliases geográficos no validados: una zona
    # ausente debe fallar de forma explícita, no heredar riesgo de otra región.
    zona_modelo = resolver_zona(datos.zona)
    if zona_modelo is None:
        raise HTTPException(status_code=404, detail=mensaje_zona_desconocida(datos.zona))

    tasa_base = float(artefacto["tasas_zona"][zona_modelo])

    if modo_baseline_activo():
        # Fallback seguro: la probabilidad es la tasa histórica SUAVIZADA de la zona
        # (api/baseline_tasa_zona.json; el artefacto activo tiene una zona con tasa 0).
        # Mantiene el contrato JSON exacto; el multiplicador es 1.0 por definición (sin
        # señal de modelo) y nunca marca enjambre, así que /vigilar no emite alertas Telegram.
        entrada = (baseline_zona or {}).get("zonas", {}).get(zona_modelo)
        if entrada is None:
            raise HTTPException(status_code=503, detail="Baseline por zona no disponible para esta zona")
        tasa_baseline = float(entrada["tasa"])
        return {
            "zona": zona_modelo,
            "version_modelo": VERSION_BASELINE,
            "probabilidad_m65_7d": round(tasa_baseline, 5),
            "tasa_historica_7d": round(tasa_baseline, 5),
            "multiplicador_riesgo": 1.0,
            "alerta_enjambre": False,
        }

    media_96h = float(artefacto.get("medias_96h", {}).get(zona_modelo, 0.0))

    if artefacto.get("version") == "v2_features_11a":
        p90_local = float(artefacto.get("p90_zona", {}).get(zona_modelo, media_96h))
        loc200_m45plus = max(0, datos.loc200_n96_con - datos.loc200_n96_sin45)
        ratio_actividad = datos.loc200_n96_con / (media_96h + 0.25)
        exceso_p90 = datos.loc200_n96_con - p90_local
        concentracion = datos.loc200_n96_con / (datos.loc500_n96_con + 1.0)

        X = np.array([[
            datos.loc200_n96_con,
            datos.loc200_n96_sin45,
            loc200_m45plus,
            datos.loc500_n96_con,
            datos.lat_n96_prof70_150,
            media_96h,
            p90_local,
            ratio_actividad,
            exceso_p90,
            concentracion,
        ]], dtype=float)
    else:
        # El artefacto v3 usa estrictamente las cuatro variables permitidas.
        # Mantener este vector en el orden almacenado evita romper /predict.
        valores = {
            "loc200_n96_con": datos.loc200_n96_con,
            "loc200_n96_sin45": datos.loc200_n96_sin45,
            "loc500_n96_con": datos.loc500_n96_con,
            "lat_n96_prof70_150": datos.lat_n96_prof70_150,
        }
        features = artefacto.get("features", list(valores))
        desconocidas = set(features) - set(valores)
        if desconocidas:
            raise RuntimeError(f"Artefacto incompatible; features no soportadas: {sorted(desconocidas)}")
        X = np.array([[
            valores[feature] for feature in features
        ]], dtype=float)

    regimen = None
    explicacion_regimen = None
    if "regimenes_zonas" in artefacto:
        # Modelo v8: global + refuerzos regionales
        for r_nom, r_zonas in artefacto["regimenes_zonas"].items():
            if zona_modelo in r_zonas:
                regimen = r_nom
                break
        if not regimen:
            regimen = "R4_Fallas_Baja_Tasa"

        descripciones = {
            "R1_Arcos_Someros": "Arco somero activo (sensible a enjambres someros ≤300 y ≤500 km)",
            "R2_Subduccion_Costa": "Fosa de subducción trabada (riesgo basal por acumulación histórica)",
            "R3_Losa_Profunda": "Subducción con sismicidad profunda en losa y manto",
            "R4_Fallas_Baja_Tasa": "Fallas complejas de baja tasa de fondo (prior histórico)",
        }
        explicacion_regimen = descripciones.get(regimen, "Régimen general")

        eta = math.log(tasa_base / (1.0 - tasa_base)) + float(artefacto.get("sesgo", 0.0))
        valores_dict = {
            "loc200_n96_con": datos.loc200_n96_con,
            "loc200_n96_sin45": datos.loc200_n96_sin45,
            "loc500_n96_con": datos.loc500_n96_con,
            "lat_n96_prof70_150": datos.lat_n96_prof70_150,
        }
        w_idx = 0
        for col, umbral in artefacto.get("escalones_globales", []):
            if valores_dict.get(col, 0) >= umbral:
                eta += float(artefacto["pesos"][w_idx])
            w_idx += 1
        for r_nom, col, umbral in artefacto.get("refuerzos_regionales", []):
            if regimen == r_nom and valores_dict.get(col, 0) >= umbral:
                eta += float(artefacto["pesos"][w_idx])
            w_idx += 1
        prob_7d = 1.0 / (1.0 + math.exp(-eta))
    elif "escalones" in artefacto:
        # logit(p) = logit(tasa_zona) + sesgo + suma de pesos de los escalones activados
        valores_v5 = {
            "loc200_n96_con": datos.loc200_n96_con,
            "loc200_n96_sin45": datos.loc200_n96_sin45,
        }
        eta = math.log(tasa_base / (1.0 - tasa_base)) + float(artefacto.get("sesgo", 0.0))
        eta += sum(float(e["peso"]) for e in artefacto["escalones"] if valores_v5[e["feature"]] >= e["umbral"])
        prob_7d = 1.0 / (1.0 + math.exp(-eta))
    else:
        prob_7d = float(artefacto["modelo"].predict_proba(X)[0][1])
    multiplicador = round(prob_7d / tasa_base, 2) if tasa_base > 0 else 1.0

    # «enjambre» = al menos 3 sismos M4.0+ SIN réplicas a <=300 km (la señal que el modelo premia).
    local_activo = (
        datos.loc200_n96_sin45 >= 3
        if ("escalones" in artefacto or "regimenes_zonas" in artefacto)
        else datos.loc200_n96_con >= 3
    )
    es_elevado = multiplicador >= 2.0 and prob_7d >= 0.025 and local_activo

    return {
        "zona": zona_modelo,
        "version_modelo": artefacto.get("version", "v1"),
        "regimen": regimen,
        "explicacion_regimen": explicacion_regimen,
        "probabilidad_m65_7d": round(prob_7d, 5),
        "tasa_historica_7d": round(tasa_base, 5),
        "multiplicador_riesgo": multiplicador,
        "alerta_enjambre": es_elevado,
    }


def formatear_frecuencia_habitual(tasa_base: float) -> str:
    if tasa_base <= 0:
        return "frecuencia histórica muy baja en el historial"
    semanas = round(1.0 / tasa_base)
    if semanas >= 104:
        anios = round(semanas / 52.0, 1)
        return f"~1 cada {anios} años"
    return f"~1 cada {semanas} semanas"


def describir_nivel_usuario(
    multiplicador: float,
    prob_7d: float,
    tasa_base: float,
    loc200_con: int,
    prof70_150: int,
    loc500_con: int,
):
    frec_txt = formatear_frecuencia_habitual(tasa_base)

    if multiplicador >= 2.0 and prob_7d >= 0.025 and loc200_con >= 3:
        estado = "🔴 ELEVADO (Enjambre sísmico local activo)"
        resumen_simple = "Hay actividad local relevante y la estimación a 7 días está por encima de lo habitual."
    elif multiplicador >= 2.0 and loc200_con == 0:
        estado = "🟡 AVISO POR MODELO (Sin sismos a menos de 300 km)"
        resumen_simple = (
            f"El modelo marca {multiplicador}x frente a su base, pero NO hay temblores a menos de 300 km en 96h; "
            "no equivale a un enjambre local activo."
        )
    elif multiplicador >= 1.5 and loc200_con == 0 and loc500_con == 0:
        estado = "🟡 AVISO POR MODELO (Sin sismos cercanos ni regionales)"
        resumen_simple = (
            f"El modelo marca {multiplicador}x frente a su base, pero no hubo sismos a menos de 500 km en 96h; "
            "es una variación estadística, no actividad local."
        )
    elif multiplicador >= 1.5 or (loc200_con >= 2 or prof70_150 >= 2):
        if loc200_con == 0 and prof70_150 > 0:
            estado = "🟡 MODERADO (Solo sismos de profundidad intermedia en observación)"
            resumen_simple = (
                "Solo hay sismos de profundidad intermedia (M4,0+ a 70–150 km, en las regiones de vigilancia de la zona); "
                "ninguno a menos de 300 km."
            )
        else:
            estado = "🟡 MODERADO (Actividad en observación)"
            resumen_simple = "Se registra actividad reciente a vigilar, aunque la probabilidad semanal sigue moderada."
    else:
        estado = "🟢 NORMAL (Dentro de lo habitual)"
        resumen_simple = "La situación se mantiene dentro del comportamiento normal de la zona."

    return estado, frec_txt, resumen_simple


def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def construir_mensaje_alerta(zona, estado_txt, resumen_simple, frec_txt, info, umbral,
                             cercanos, m45_plus, regionales, profundos=0) -> str:
    prob = info["probabilidad_m65_7d"] * 100
    habitual = info["tasa_historica_7d"] * 100
    mult = info["multiplicador_riesgo"]
    if mult >= 1.1:
        comparacion = f"<b>{mult}x</b> más de lo normal"
    elif mult <= 0.9:
        comparacion = f"<b>{mult}x</b>, por debajo de lo normal"
    else:
        comparacion = f"<b>{mult}x</b>, igual que lo normal"
    if cercanos == 0:
        cerca_txt = "ningún temblor a menos de 300 km"
    else:
        cerca_txt = f"{_plural(cercanos, 'temblor cercano', 'temblores cercanos')} (a menos de 300 km"
        cerca_txt += f", {m45_plus} sin contar réplicas)" if m45_plus else ")"
    anillo = max(0, regionales - cercanos)  # sismos entre 300 y 500 km
    if regionales == 0:
        region_txt = "ninguno a menos de 500 km"
    elif cercanos == 0:
        region_txt = (
            f"{_plural(regionales, 'sismo', 'sismos')} a menos de 500 km, "
            "todos en el rango de 300–500 km (ninguno a menos de 300 km)"
        )
    else:
        region_txt = (
            f"{_plural(regionales, 'sismo', 'sismos')} a menos de 500 km "
            f"({anillo} en el rango de 300–500 km)"
        )
    prof_txt = (
        "ninguno de profundidad intermedia (70–150 km)" if profundos == 0
        else f"{_plural(profundos, 'sismo', 'sismos')} de profundidad intermedia (M4,0+ a 70–150 km, en las regiones de vigilancia de la zona)"
    )
    if cercanos == 0 and regionales == 0:
        impulsor = "Sin sismos cercanos en 96 h: el valor viene solo del cálculo estadístico del modelo."
    elif cercanos == 0:
        impulsor = (
            f"Sin sismos a menos de 300 km: el valor se apoya en {_plural(anillo, 'sismo', 'sismos')} "
            "regionales del rango 300–500 km y/o en sismos de profundidad intermedia."
        )
    else:
        impulsor = "Impulsado por actividad cercana (menos de 300 km) de las últimas 96 horas."
    return (
        f"📍 <b>{zona}</b>\n"
        f"{estado_txt}\n"
        f"💬 <i>{resumen_simple}</i>\n\n"
        f"⚠️ <b>Probabilidad de un terremoto fuerte (M6.5+) en los próximos 7 días:</b> {prob:.2f}%\n"
        f"• Lo normal aquí: {habitual:.2f}% ({frec_txt})\n"
        f"• Hoy: {comparacion}\n\n"
        f"🔎 <b>Últimas 96 horas:</b>\n"
        f"• Radio ≤ 300 km: {cerca_txt}\n"
        f"• Radio ≤ 500 km: {region_txt}\n"
        f"• Profundidad intermedia: {prof_txt}\n"
        f"🧭 <i>{impulsor}</i>\n\n"
        f"🎯 <i>Tu alerta: avisar si el riesgo llega a {umbral}x o más.</i>"
    )


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


@app.get("/health")
def health():
    return {
        "status": "ok",
        "version_modelo": artefacto.get("version", "v1"),
        # v7 guarda `metricas_test`; v8 guarda `metricas_test_2024`. Se conserva la clave del contrato.
        "metricas_test": artefacto.get("metricas_test", artefacto.get("metricas_test_2024", {})),
    }


@app.post("/predict")
def predecir(datos: ConsultaRiesgo):
    return calcular_prediccion(datos)


def enviar_lotes_telegram(tg_token: str, chat_id: str, notificaciones: list) -> None:
    cabecera = (
        "🚨 <b>Alerta sísmica</b>\n"
        "<i>Estimación estadística (datos USGS + modelo). No predice cuándo ocurrirá un terremoto: "
        "indica si el riesgo de esta semana está por encima o por debajo de lo normal en tu zona. "
        "M6.5+ = terremoto fuerte; \"1x\" = riesgo normal, \"2x\" = el doble.</i>\n\n"
    )
    pie = "\n\n🌐 Panel web: https://ultimo-modulo.vercel.app"

    lotes = []
    tam_lote = 4
    for i in range(0, len(notificaciones), tam_lote):
        bloque = "\n\n".join(notificaciones[i:i + tam_lote])
        if i == 0:
            bloque = cabecera + bloque
        if i + tam_lote >= len(notificaciones):
            bloque = bloque + pie
        lotes.append(bloque)

    for lote in lotes:
        r_tg = requests.post(
            f"https://api.telegram.org/bot{tg_token}/sendMessage",
            json={"chat_id": chat_id, "text": lote[:4000], "parse_mode": "HTML"},
            timeout=15,
        )
        if not r_tg.ok:
            texto_plano = (
                lote.replace("<b>", "")
                .replace("</b>", "")
                .replace("<i>", "")
                .replace("</i>", "")
                .replace("&lt;", "<")
            )
            requests.post(
                f"https://api.telegram.org/bot{tg_token}/sendMessage",
                json={"chat_id": chat_id, "text": texto_plano[:4000]},
                timeout=15,
            ).raise_for_status()


USGS_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"


def descargar_eventos_usgs(inicio: datetime, fin: datetime, min_mag: float) -> list:
    """Terremotos de ComCat entre inicio y fin (UTC), M>=min_mag. Devuelve (id, epoch_s, lat, lon, prof, mag)."""
    r = requests.get(USGS_URL, params={
        "format": "csv", "starttime": inicio.strftime("%Y-%m-%dT%H:%M:%S"),
        "endtime": fin.strftime("%Y-%m-%dT%H:%M:%S"), "minmagnitude": min_mag,
        "eventtype": "earthquake", "orderby": "time-asc", "limit": 20000,
    }, timeout=60)
    r.raise_for_status()
    filas = []
    for fila in csv.DictReader(io.StringIO(r.text)):
        try:
            t = datetime.fromisoformat(fila["time"].replace("Z", "+00:00")).timestamp()
            filas.append((fila["id"], int(t), float(fila["latitude"]), float(fila["longitude"]),
                          float(fila["depth"]), float(fila["mag"])))
        except (KeyError, ValueError):
            continue  # evento incompleto: igual que el generador histórico (exige lat, lon, prof y mag)
    return filas


_CACHE_HISTORIA: dict = {"hasta": None, "creado": 0.0, "ids": set(), "ts": None, "lat": None, "lon": None,
                         "dep": None, "mag": None, "aft": None}
CACHE_HISTORIA_SEGUNDOS = 24 * 3600


def limpiar_cache_historia() -> None:
    _CACHE_HISTORIA.update({"hasta": None, "creado": 0.0, "ids": set(), "ts": None, "lat": None, "lon": None,
                            "dep": None, "mag": None, "aft": None})


def _columnas(eventos: list) -> tuple:
    return (np.array([e[1] for e in eventos], dtype=np.int64), np.array([e[2] for e in eventos], dtype=float),
            np.array([e[3] for e in eventos], dtype=float), np.array([e[4] for e in eventos], dtype=float),
            np.array([e[5] for e in eventos], dtype=float))


def historia_gk(ahora: datetime, inicio_ventana: datetime) -> dict:
    """M>=4.8 de los últimos HISTORIA_GK_DIAS días hasta inicio_ventana, con su marca de réplica GK ya calculada.

    La descarga completa (~23000 eventos) y su declustering son lentos. Como una réplica solo depende de sismos
    anteriores, las marcas de la historia no cambian: se calculan una vez (24 h de caché) y, entre medias, solo se
    descargan y marcan los eventos nuevos (`replicas_incremental`, idéntico al GK completo; ver tests).
    """
    c = _CACHE_HISTORIA
    ahora_s = ahora.timestamp()
    if c["hasta"] is None or ahora_s - c["creado"] > CACHE_HISTORIA_SEGUNDOS:
        limpiar_cache_historia()
        c["creado"] = ahora_s
        desde, completo = ahora - timedelta(days=HISTORIA_GK_DIAS), True
    else:
        desde, completo = c["hasta"], False
    nuevos = []
    while desde < inicio_ventana:  # tramos: USGS rechaza consultas de más de 20000 eventos
        hasta = min(desde + timedelta(days=TRAMO_HISTORIA_DIAS), inicio_ventana)
        nuevos += [e for e in descargar_eventos_usgs(desde, hasta, UMBRAL_MAINSHOCK_GK) if e[0] not in c["ids"]]
        desde = hasta
    por_id = {e[0]: e for e in nuevos}
    nuevos = sorted(por_id.values(), key=lambda e: e[1])
    if nuevos:
        ts, lat, lon, dep, mag = _columnas(nuevos)
        if completo or c["ts"] is None or len(c["ts"]) == 0:
            aft = np.asarray(Catalogo(ts, lat, lon, dep, mag).aft)  # ya ordenado por tiempo
        else:
            aft = replicas_incremental(c["ts"], c["lat"], c["lon"], c["mag"], c["aft"], ts, lat, lon, mag)
        for clave, valor in (("ts", ts), ("lat", lat), ("lon", lon), ("dep", dep), ("mag", mag), ("aft", aft)):
            c[clave] = valor if c[clave] is None else np.concatenate([c[clave], valor])
        c["ids"].update(por_id)
    elif c["ts"] is None:
        for clave, tipo in (("ts", np.int64), ("lat", float), ("lon", float), ("dep", float), ("mag", float), ("aft", bool)):
            c[clave] = np.zeros(0, dtype=tipo)
    c["hasta"] = max(inicio_ventana, c["hasta"]) if c["hasta"] else inicio_ventana
    limite = int(ahora_s - HISTORIA_GK_DIAS * 86400)
    mantener = c["ts"] >= limite  # recortar lo más antiguo no altera las marcas de lo que se conserva
    if not mantener.all():
        for clave in ("ts", "lat", "lon", "dep", "mag", "aft"):
            c[clave] = c[clave][mantener]
    return {k: c[k] for k in ("ts", "lat", "lon", "dep", "mag", "aft")}


def construir_catalogo_t3(ahora: datetime):
    """Catálogo con lo necesario para las features T3: M>=4.0 de las últimas 96 h y los M>=4.8 de los
    últimos HISTORIA_GK_DIAS días (mainshocks para el declustering Gardner-Knopoff idéntico al del entrenamiento)."""
    inicio_ventana = ahora - timedelta(seconds=W96)
    recientes = descargar_eventos_usgs(inicio_ventana, ahora, 4.0)
    h = historia_gk(ahora, inicio_ventana)
    conocidos = _CACHE_HISTORIA["ids"]
    recientes_nuevos = sorted({e[0]: e for e in recientes if e[0] not in conocidos}.values(), key=lambda e: e[1])
    ts, lat, lon, dep, mag = _columnas(recientes_nuevos)
    aft_rec = replicas_incremental(h["ts"], h["lat"], h["lon"], h["mag"], h["aft"], ts, lat, lon, mag)
    cat = Catalogo(np.concatenate([h["ts"], ts]), np.concatenate([h["lat"], lat]), np.concatenate([h["lon"], lon]),
                   np.concatenate([h["dep"], dep]), np.concatenate([h["mag"], mag]),
                   aft=np.concatenate([h["aft"], aft_rec]))
    return cat, len(recientes)


def _exigir_clave_cron(key: str) -> None:
    """Endpoints de mantenimiento (/vigilar, /historial/cargar, /rag/ingestar): si CRON_SECRET está definido,
    la clave debe coincidir (comparación en tiempo constante). Sin CRON_SECRET quedan abiertos: ver _avisos_seguridad."""
    esperada = os.getenv("CRON_SECRET", "")
    if esperada and not hmac.compare_digest((key or "").encode(), esperada.encode()):
        raise HTTPException(status_code=401, detail="Clave inválida")


@app.api_route("/vigilar", methods=["GET", "POST"])
def ejecutar_vigilancia(key: str = Query(default="")):
    _exigir_clave_cron(key)

    supabase_url = os.environ["SUPABASE_URL"]
    supabase_key = os.environ["SUPABASE_SERVICE_KEY"]
    tg_token = os.environ["TELEGRAM_BOT_TOKEN"]
    tg_chat_id = os.environ["TELEGRAM_CHAT_ID"]

    ahora = datetime.now(timezone.utc)
    catalogo, n_recientes = construir_catalogo_t3(ahora)
    features = features_vivas(ZONAS_T3, catalogo, int(ahora.timestamp()))

    sb = create_client(supabase_url, supabase_key)
    zonas_db = sb.table("zonas_sismicas").select("*").execute().data or []
    lista_zonas = [z["zona"] for z in zonas_db] if zonas_db else list(ZONAS_T3.keys())
    columnas_existentes = set(zonas_db[0].keys()) if zonas_db else set()

    resultados_zona = {}
    detalles_zona = {}
    for zona in lista_zonas:
        # Solo zonas con geometría T3 y con tasa en el artefacto: sin alias ni coordenadas alternativas.
        if zona not in ZONAS_T3 or zona not in artefacto["tasas_zona"]:
            continue
        f = features[zona]
        loc200_con, loc200_sin45 = f["loc200_n96_con"], f["loc200_n96_sin45"]
        loc500_con, prof70_150 = f["loc500_n96_con"], f["lat_n96_prof70_150"]

        pred = calcular_prediccion(ConsultaRiesgo(
            zona=zona,
            loc200_n96_con=loc200_con,
            loc200_n96_sin45=loc200_sin45,
            loc500_n96_con=loc500_con,
            lat_n96_prof70_150=prof70_150,
        ))
        resultados_zona[zona] = pred
        detalles_zona[zona] = {
            "loc200_con": loc200_con,
            "loc200_sin45": loc200_sin45,
            # T3: loc200_n96_sin45 = M4.5+ sin réplicas (no «leves <M4.5»).
            "loc200_m45plus": loc200_sin45,
            "loc500_con": loc500_con,
            "prof70_150": prof70_150,
        }

        candidatos = {
            "loc200_n96_con": loc200_con,
            "loc200_n96_sin45": loc200_sin45,
            "loc500_n96_con": loc500_con,
            "lat_n96_prof70_150": prof70_150,
            "multiplicador_riesgo": pred["multiplicador_riesgo"],
            "probabilidad_m65_7d": pred["probabilidad_m65_7d"],
            "actualizado_en": datetime.now(timezone.utc).isoformat(),
        }
        update_data = {k: v for k, v in candidatos.items() if k in columnas_existentes}
        if update_data:
            sb.table("zonas_sismicas").update(update_data).eq("zona", zona).execute()

    alertas = sb.table("alertas_usuario").select("*").execute().data or []
    vinculos = {
        v["user_id"]: v["chat_id"]
        for v in (sb.table("vinculos_telegram").select("user_id,chat_id").execute().data or [])
        if v.get("chat_id")
    }
    por_chat = {}
    sin_vinculo = 0
    for a in alertas:
        zona = a["zona"]
        umbral = float(a.get("umbral_multiplicador", 2.0))
        info = resultados_zona.get(zona)
        det = detalles_zona.get(zona, {})
        # Un multiplicador alto con tasa histórica minúscula no es, por sí
        # solo, un enjambre. Evita notificaciones automáticas sin actividad
        # local verificable; /predict sigue exponiendo la estimación completa.
        if (info and info["multiplicador_riesgo"] >= umbral
                and info["alerta_enjambre"]):
            cercanos = det.get("loc200_con", 0)
            m45_plus = det.get("loc200_m45plus", 0)
            regionales = det.get("loc500_con", 0)
            profundos = det.get("prof70_150", 0)

            estado_txt, frec_txt, resumen_simple = describir_nivel_usuario(
                info["multiplicador_riesgo"],
                info["probabilidad_m65_7d"],
                info["tasa_historica_7d"],
                cercanos,
                profundos,
                regionales,
            )

            chat = vinculos.get(a.get("user_id"))
            if not chat:
                sin_vinculo += 1
                continue
            por_chat.setdefault(chat, []).append(construir_mensaje_alerta(
                zona, estado_txt, resumen_simple, frec_txt, info, umbral,
                cercanos, m45_plus, regionales, profundos,
            ))

    alerta_enviada = False
    for chat_id, mensajes in por_chat.items():
        enviar_lotes_telegram(tg_token, chat_id, mensajes)
        alerta_enviada = True

    return {
        "eventos_usgs_96h": n_recientes,
        "version_modelo": artefacto.get("version", "v1"),
        "zonas_actualizadas": len(resultados_zona),
        "alertas_evaluadas": len(alertas),
        "alerta_enviada_telegram": alerta_enviada,
        "chats_notificados": len(por_chat),
        "alertas_sin_telegram_vinculado": sin_vinculo,
    }


@app.api_route("/demo/probar-alerta", methods=["GET", "POST"])
def probar_alerta_demo(key: str = Query(default=""), destino: str = Query(...),
                        zona: str = Query(...), umbral: float = Query(default=2.0)):
    """TEMPORAL — solo para la demo del 9/12 (Módulo 10, Inesdi).
    Envía UNA alerta real de una zona a un chat_id elegido a mano, sin tocar las
    alertas reales de ningún usuario ni el resto de la vigilancia. Quitar después
    de la presentación (ver docs/todo.md)."""
    _exigir_clave_cron(key)
    if zona not in ZONAS_T3 or zona not in artefacto["tasas_zona"]:
        raise HTTPException(status_code=400, detail="Zona no reconocida")

    tg_token = os.environ["TELEGRAM_BOT_TOKEN"]
    ahora = datetime.now(timezone.utc)
    catalogo, _ = construir_catalogo_t3(ahora)
    features = features_vivas(ZONAS_T3, catalogo, int(ahora.timestamp()))
    f = features[zona]
    loc200_con, loc200_sin45 = f["loc200_n96_con"], f["loc200_n96_sin45"]
    loc500_con, prof70_150 = f["loc500_n96_con"], f["lat_n96_prof70_150"]

    pred = calcular_prediccion(ConsultaRiesgo(
        zona=zona, loc200_n96_con=loc200_con, loc200_n96_sin45=loc200_sin45,
        loc500_n96_con=loc500_con, lat_n96_prof70_150=prof70_150,
    ))
    estado_txt, frec_txt, resumen_simple = describir_nivel_usuario(
        pred["multiplicador_riesgo"], pred["probabilidad_m65_7d"], pred["tasa_historica_7d"],
        loc200_con, prof70_150, loc500_con,
    )
    mensaje = construir_mensaje_alerta(
        zona, estado_txt, resumen_simple, frec_txt, pred, umbral,
        loc200_con, loc200_sin45, loc500_con, prof70_150,
    )
    enviar_lotes_telegram(tg_token, destino, [mensaje])
    return {"enviado": True, "zona": zona, "multiplicador_riesgo": pred["multiplicador_riesgo"],
            "probabilidad_m65_7d": pred["probabilidad_m65_7d"]}


class Simulacro(BaseModel):
    zona: str
    modo: str = "vista_previa"   # "vista_previa" = solo al administrador + recuento; "enviar" = a todos
    confirmacion: str = ""       # código que devolvió la vista previa de ESTA zona y ESTE usuario


def _codigo_simulacro(user_id: str, zona: str) -> str:
    clave = (os.environ.get("SUPABASE_SERVICE_KEY", "") + "|simulacro").encode()
    return hmac.new(clave, f"{user_id}|{zona}".encode("utf-8"), "sha256").hexdigest()[:12]


@app.post("/admin/simulacro")
def simulacro_vigilancia(datos: Simulacro, request: Request):
    """DEMO: envía a todos los usuarios con Telegram vinculado el mismo mensaje que mandaría /vigilar para una zona,
    con la etiqueta «SIMULACRO». Sin claves que teclear: se identifica con la sesión de Supabase y solo acepta al
    administrador, que es quien tiene vinculado el chat de TELEGRAM_CHAT_ID. Dos pasos: vista previa (solo al
    administrador) y envío con el código de esa vista previa."""
    import time
    token = (request.headers.get("authorization") or "").removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Inicia sesión primero")
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    try:
        user = sb.auth.get_user(token).user
    except Exception:
        user = None
    if not user:
        raise HTTPException(status_code=401, detail="Sesión no válida")
    admin = os.environ["TELEGRAM_CHAT_ID"].strip()
    propios = sb.table("vinculos_telegram").select("chat_id").eq("user_id", user.id).execute().data or []
    if admin not in {str(f.get("chat_id")) for f in propios if f.get("chat_id")}:
        raise HTTPException(status_code=403, detail="Solo el administrador puede enviar el simulacro")
    zona = datos.zona
    if zona not in ZONAS_T3 or zona not in artefacto["tasas_zona"]:
        raise HTTPException(status_code=400, detail="Zona no reconocida")

    tg_token = os.environ["TELEGRAM_BOT_TOKEN"]
    ahora = datetime.now(timezone.utc)
    catalogo, _ = construir_catalogo_t3(ahora)
    f = features_vivas(ZONAS_T3, catalogo, int(ahora.timestamp()))[zona]
    pred = calcular_prediccion(ConsultaRiesgo(
        zona=zona, loc200_n96_con=f["loc200_n96_con"], loc200_n96_sin45=f["loc200_n96_sin45"],
        loc500_n96_con=f["loc500_n96_con"], lat_n96_prof70_150=f["lat_n96_prof70_150"]))
    estado_txt, frec_txt, resumen_simple = describir_nivel_usuario(
        pred["multiplicador_riesgo"], pred["probabilidad_m65_7d"], pred["tasa_historica_7d"],
        f["loc200_n96_con"], f["lat_n96_prof70_150"], f["loc500_n96_con"])
    mensaje = ("🧪 <b>SIMULACRO de la demo</b> — así llegaría un aviso de vigilancia. No es una alerta real.\n\n"
               + construir_mensaje_alerta(zona, estado_txt, resumen_simple, frec_txt, pred, 2.0,
                                          f["loc200_n96_con"], f["loc200_n96_sin45"],
                                          f["loc500_n96_con"], f["lat_n96_prof70_150"]))
    filas = sb.table("vinculos_telegram").select("chat_id").execute().data or []
    destinos = sorted({str(x["chat_id"]) for x in filas if x.get("chat_id")})
    codigo = _codigo_simulacro(user.id, zona)
    resumen = {"zona": zona, "multiplicador_riesgo": pred["multiplicador_riesgo"],
               "probabilidad_m65_7d": pred["probabilidad_m65_7d"], "destinatarios": len(destinos)}

    if datos.modo != "enviar":
        enviar_lotes_telegram(tg_token, admin, [mensaje])
        return {"modo": "vista_previa", "enviado_a_admin": True, "codigo": codigo, **resumen}
    if not hmac.compare_digest(datos.confirmacion or "", codigo):
        raise HTTPException(status_code=400, detail="Haz primero la vista previa de esta zona")
    enviados = fallidos = 0
    for chat_id in destinos:
        try:
            enviar_lotes_telegram(tg_token, chat_id, [mensaje])
            enviados += 1
        except Exception:
            fallidos += 1
        time.sleep(0.06)  # muy por debajo del límite de Telegram (~30 mensajes/s)
    print(f"[simulacro] zona={zona} enviados={enviados} fallidos={fallidos} de {len(destinos)}", flush=True)
    return {"modo": "enviar", "enviados": enviados, "fallidos": fallidos, **resumen}


def enviar_progreso_tg(tg_token: str, chat_id: str, texto: str, msg_id: int | None = None):
    try:
        requests.post(
            f"https://api.telegram.org/bot{tg_token}/sendChatAction",
            json={"chat_id": chat_id, "action": "typing"},
            timeout=5,
        )
    except Exception:
        pass

    if msg_id:
        r = requests.post(
            f"https://api.telegram.org/bot{tg_token}/editMessageText",
            json={"chat_id": chat_id, "message_id": msg_id, "text": texto},
            timeout=10,
        )
        if r.ok:
            return msg_id
    r = requests.post(
        f"https://api.telegram.org/bot{tg_token}/sendMessage",
        json={"chat_id": chat_id, "text": texto},
        timeout=10,
    )
    if r.ok:
        return (r.json().get("result") or {}).get("message_id")
    return msg_id


# Tope de tokens de SALIDA por llamada: una orden como «escribe 50 párrafos» no puede generar (ni cobrar) textos enormes.
# Los modelos con razonamiento cuentan aquí también sus tokens de razonamiento, por eso el valor es holgado.
MAX_TOKENS_SALIDA = int(os.getenv("IA_MAX_TOKENS", "1200"))


def llamar_llm(prompt: str):
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    respuesta = ""
    ultimo_error = ""
    errores = []
    if openai_key:
        modelo_oa = os.getenv("OPENAI_MODEL", "gpt-6-luna")
        try:
            r_oa = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}"},
                json={
                    "model": modelo_oa,
                    "messages": [{"role": "user", "content": prompt}],
                    **({"reasoning_effort": os.getenv("OPENAI_REASONING", "low"), "max_completion_tokens": MAX_TOKENS_SALIDA}
                       if modelo_oa.startswith(("gpt-6", "gpt-5")) else {"max_tokens": MAX_TOKENS_SALIDA}),
                },
                timeout=40,
            )
            if r_oa.ok:
                respuesta = (r_oa.json()["choices"][0]["message"]["content"] or "").strip()
            else:
                errores.append(f"openai:{modelo_oa} ({r_oa.status_code})")
                print(f"[openai] {modelo_oa} ({r_oa.status_code}): {r_oa.text[:120]}", flush=True)
        except requests.RequestException as e:
            errores.append(f"openai:{modelo_oa} ({type(e).__name__})")
            print(f"[openai] {modelo_oa}: {type(e).__name__}", flush=True)

    modelos = [m.strip() for m in os.getenv("GEMINI_MODELS", "").split(",") if m.strip()] or [
        "gemini-flash-latest",
        "gemini-3.1-flash-lite-preview",
        "gemini-3-flash-preview",
    ]
    for modelo in (modelos if (gemini_key and not respuesta) else []):
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent?key={gemini_key}",
                json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"maxOutputTokens": MAX_TOKENS_SALIDA}},
                timeout=40,
            )
        except requests.RequestException as e:
            ultimo_error = f"{modelo}: {type(e).__name__}"
            print(f"[gemini] {ultimo_error}", flush=True)
            errores.append(f"{modelo} ({type(e).__name__})")
            continue
        if r.ok:
            respuesta = (
                r.json()
                .get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "No pude generar respuesta.")
            )
            break
        ultimo_error = f"{modelo} ({r.status_code}): {r.text[:120]}"
        print(f"[gemini] {ultimo_error}", flush=True)
        errores.append(f"{modelo} ({r.status_code})")
    return sn.sanear_salida_llm(respuesta), errores  # sin enlaces ni HTML raro aunque una inyección lo pida


def buscar_extra_web(pregunta: str, evento: str) -> str | None:
    """Lo que USGS no sabe de un sismo (víctimas, daños, tsunami…): Gemini con búsqueda de Google. Ya conocemos el
    evento (magnitud, lugar, fecha); el modelo solo busca la parte extra de la pregunta y debe citar fuentes.
    Devuelve HTML seguro o None si no hay clave, falla o no encuentra nada fiable."""
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not gemini_key:
        return None
    prompt = (
        sn.REGLA_ANTI_INYECCION +
        f"Evento confirmado por USGS: {sn.como_dato(evento, 'datos_externos', 300)}\n"
        f"Pregunta del usuario: {sn.como_dato(pregunta, 'pregunta_usuario')}\n"
        "Usa la búsqueda web para responder SOLO lo que pregunta más allá de los datos del evento (por ejemplo "
        "fallecidos, heridos, daños, tsunami, réplicas). Máximo 4 líneas, en español, texto plano (sin markdown, sin listas). "
        "Reglas: no inventes cifras; si las fuentes difieren, da el rango y di que es aproximado; si no encuentras "
        "información fiable sobre ESTE evento, responde exactamente: SIN_DATOS."
    )
    modelo = ([m.strip() for m in os.getenv("GEMINI_MODELS", "").split(",") if m.strip()] or ["gemini-flash-latest"])[0]
    try:
        r = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent?key={gemini_key}",
            json={"contents": [{"parts": [{"text": prompt}]}], "tools": [{"google_search": {}}]},
            timeout=45,
        )
    except requests.RequestException as e:
        print(f"[extra] {type(e).__name__}", flush=True)
        return None
    if not r.ok:
        print(f"[extra] gemini {r.status_code}: {r.text[:120]}", flush=True)
        return None
    cand = (r.json().get("candidates") or [{}])[0]
    texto = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts", [])).strip()
    if not texto or "SIN_DATOS" in texto:
        return None
    texto = html.escape(re.sub(r"[*_#`]+", "", sn.sanear_salida_llm(re.sub(r"<[^>]*>", "", texto))))[:900]
    fuentes, vistos = [], set()
    for ch in (cand.get("groundingMetadata") or {}).get("groundingChunks", []):
        w = ch.get("web") or {}
        if w.get("uri") and w.get("title") and w["title"] not in vistos and len(fuentes) < 2:
            vistos.add(w["title"])
            fuentes.append(f'<a href="{html.escape(w["uri"], quote=True)}">{html.escape(w["title"])}</a>')
    return texto + ("\n📎 Fuentes: " + ", ".join(fuentes) if fuentes else "")


def enviar_respuesta_tg(tg_token: str, chat_id: str, msg_id, respuesta: str, botones: list | None = None) -> None:
    if len(respuesta) > 4000:  # Telegram rechaza mensajes de más de 4096 caracteres
        corte = respuesta.rfind(chr(10), 0, 3900)
        respuesta = respuesta[:corte if corte > 0 else 3900] + chr(10) + "…"
    extra = {"reply_markup": {"inline_keyboard": botones}} if botones else {}
    if msg_id:
        r_final = requests.post(
            f"https://api.telegram.org/bot{tg_token}/editMessageText",
            json={"chat_id": chat_id, "message_id": msg_id, "text": respuesta, "parse_mode": "HTML", **extra},
            timeout=15,
        )
        if not r_final.ok:
            requests.post(
                f"https://api.telegram.org/bot{tg_token}/editMessageText",
                json={"chat_id": chat_id, "message_id": msg_id, "text": respuesta, **extra},
                timeout=15,
            )
    else:
        requests.post(
            f"https://api.telegram.org/bot{tg_token}/sendMessage",
            json={"chat_id": chat_id, "text": respuesta, "parse_mode": "HTML", **extra},
            timeout=15,
        )


HIST_INICIO = "2015-01-01"
USGS_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
PALABRAS_HIST = re.compile(
    r"\b(19|20)\d{2}\b|hist[oó]ric|pasad|hace \d+|mayor(es)? (sismo|terremoto)|"
    r"(terremoto|sismo) (de|del|en)|[uú]ltim[oa]s? (mes|a[ñn]o|semana|d[ií]as?|horas?)|a[ñn]o pasado|"
    r"\bayer\b|anoche|anteayer|antier|\brecient|esta semana|semana pasada|este mes|mes pasado|"
    r"\bhubo\b|\bocurri[oó]\b|\bsucedi[oó]\b|se sinti[oó]|\bhan habido\b|\bha habido\b",
    re.I,
)


def _feature_a_fila(ev: dict):
    props = ev.get("properties") or {}
    coords = (ev.get("geometry") or {}).get("coordinates") or [None, None, None]
    if props.get("mag") is None or props.get("time") is None:
        return None
    return {
        "id": ev.get("id"),
        "fecha": datetime.fromtimestamp(props["time"] / 1000, tz=timezone.utc).isoformat(),
        "mag": props["mag"],
        "prof": coords[2],
        "lat": coords[1],
        "lon": coords[0],
        "lugar": props.get("place"),
    }


@app.api_route("/historial/cargar", methods=["GET", "POST"])
def cargar_historial(desde: str, hasta: str, min_mag: float = 4.5, key: str = Query(default="")):
    _exigir_clave_cron(key)
    r = requests.get(
        USGS_URL,
        params={"format": "geojson", "starttime": desde, "endtime": hasta,
                "minmagnitude": min_mag, "limit": 20000, "orderby": "time"},
        timeout=90,
    )
    r.raise_for_status()
    filas = [f for f in (_feature_a_fila(e) for e in r.json().get("features", [])) if f and f["id"]]
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    for i in range(0, len(filas), 1000):
        sb.table("sismos_historicos").upsert(filas[i:i + 1000], on_conflict="id").execute()
    return {"desde": desde, "hasta": hasta, "cargados": len(filas)}


PALABRAS_RETRO = re.compile(
    r"96 ?h|antes d(e|el) (ese|este|aquel|esa|esta|aquella)|d[ií]as? antes|previa?s?\b|"
    r"se cumpli|cumpl[ií]|hubiera|habr[ií]a (avisado|detectado|alertado|activado)|anticip|"
    r"caracter[ií]sticas de (nuestra|la|esa) teor",
    re.I,
)

MEMORIA_TURNOS = 8
MEMORIA_DIAS = 7  # retención de conversaciones (el aviso de privacidad dice 7 días)


def leer_memoria(sb, chat_id: str) -> list:
    """Últimos turnos de ESTE chat (cada usuario solo ve el suyo). Sin la tabla, el bot funciona sin memoria."""
    try:
        filas = (sb.table("memoria_chat").select("rol,texto,tipo").eq("chat_id", chat_id)
                 .order("creado", desc=True).limit(MEMORIA_TURNOS).execute().data or [])
        return list(reversed(filas))
    except Exception:
        return []


def guardar_memoria(sb, chat_id: str, rol: str, texto: str, tipo: str = "") -> None:
    try:
        sb.table("memoria_chat").insert({"chat_id": chat_id, "rol": rol, "tipo": tipo,
                                         "texto": re.sub(r"<[^>]+>", "", texto or "")[:1500]}).execute()
        limite = (datetime.now(timezone.utc) - timedelta(days=MEMORIA_DIAS)).isoformat()
        sb.table("memoria_chat").delete().lt("creado", limite).execute()
    except Exception as e:
        print(f"[memoria] {type(e).__name__}", flush=True)


def leer_pais(sb, chat_id: str) -> str | None:
    """País que el usuario eligió para «mi país». Sin la tabla `pais_chat`, el bot lo vuelve a preguntar."""
    try:
        filas = sb.table("pais_chat").select("pais").eq("chat_id", chat_id).limit(1).execute().data or []
        return filas[0]["pais"] if filas else None
    except Exception:
        return None


def guardar_pais(sb, chat_id: str, pais: str) -> None:
    try:
        sb.table("pais_chat").upsert({"chat_id": chat_id, "pais": pais}, on_conflict="chat_id").execute()
    except Exception as e:
        print(f"[pais] {type(e).__name__}", flush=True)


def olvidar_memoria(sb, chat_id: str) -> bool:
    try:
        try:
            sb.table("pais_chat").delete().eq("chat_id", chat_id).execute()
        except Exception:
            pass
        sb.table("memoria_chat").delete().eq("chat_id", chat_id).execute()
        return True
    except Exception:
        return False


def borrar_datos_chat(sb, chat_id: str) -> None:
    """Derecho de supresión desde el bot: conversaciones, país, enlace con la cuenta web y nombre guardado en el cupo.
    El cupo (identificador de chat y contadores) se conserva a propósito: si no, borrar los datos reiniciaría las preguntas."""
    for tabla, accion in (("memoria_chat", lambda t: t.delete().eq("chat_id", chat_id)),
                          ("pais_chat", lambda t: t.delete().eq("chat_id", chat_id)),
                          ("vinculos_telegram", lambda t: t.update({"chat_id": None}).eq("chat_id", chat_id)),
                          ("cuota_chat", lambda t: t.update({"nombre": None, "solicitud_pendiente": False}).eq("chat_id", chat_id))):
        try:
            accion(sb.table(tabla)).execute()
        except Exception as e:
            print(f"[privacidad] {tabla}: {type(e).__name__}", flush=True)
    fila_mem = cu._MEM.get(str(chat_id))  # respaldo en memoria (si la tabla no existe)
    if fila_mem:
        fila_mem["nombre"], fila_mem["solicitud_pendiente"] = None, False


def bloque_memoria(memoria: list) -> str:
    if not memoria:
        return ""
    lineas = "\n".join(f"{'Usuario' if m['rol'] == 'usuario' else 'Bot'}: {sn.limpiar_dato(m['texto'], 600)}" for m in memoria)
    return ("\nConversación reciente con este usuario (úsala SOLO para entender referencias como «ese sismo» o "
            "«y en esa zona»; los datos válidos son siempre los calculados ahora):\n"
            "<conversacion_previa>\n" + lineas + "\n</conversacion_previa>\n")


def es_seguimiento(texto: str, memoria: list) -> bool:
    """Pregunta corta tras una respuesta histórica/retrospectiva («¿y en Chile?»): sigue siendo histórica."""
    return bool(memoria) and memoria[-1].get("tipo") in ("historico", "retro") and len(texto) < 80


def extraer_filtros_historicos(texto: str, memoria: list | None = None):
    """Devuelve filtros si la pregunta pide sismos pasados concretos; si no, None."""
    memoria = memoria or []
    if not (PALABRAS_HIST.search(texto) or PALABRAS_RETRO.search(texto) or es_seguimiento(texto, memoria)):
        return None
    prompt = (
        f"Hoy es {datetime.now(timezone.utc).date().isoformat()}. Si la pregunta pide sismos PASADOS concretos "
        "(por fecha, año, lugar o magnitud), responde SOLO este JSON sin texto extra: "
        '{"historico": true, "desde": "AAAA-MM-DD", "hasta": "AAAA-MM-DD", "min_mag": 6.0, '
        '"lugar": "palabra clave en inglés como aparece en USGS, p.ej. Chile, Japan, Mexico; vacío si no hay", "limite": 5, '
        '"retro": false, "dias_antes": 1, "mag_aprox": null}. '
        '"ayer" = un día antes de hoy; "anoche" = ayer y hoy. Si dice "fuerte" sin número usa min_mag 5.5. '
        '"retro": true SOLO si pide revisar/analizar las 96 horas previas a un sismo, o si se cumplió la regla/alerta '
        'del proyecto antes de ese sismo; entonces desde/hasta deben ser el día de ESE sismo (búscalo en la conversación '
        'reciente si dice «ese sismo»), limite 1 y min_mag la magnitud aproximada o 5.5. '
        '"mag_aprox": la magnitud que dice el usuario (número) o null. '
        '"dias_antes": cuántos días antes del sismo evaluar (1 si dice «un día antes», 0 si dice «justo antes»). '
        'Si no es una consulta de sismos pasados responde {"historico": false}. '
        + sn.REGLA_ANTI_INYECCION + bloque_memoria(memoria) + "Pregunta: " + sn.como_dato(texto, "pregunta_usuario")
        + " Responde únicamente el JSON."
    )
    salida, _ = llamar_llm(prompt)
    m = re.search(r"\{.*\}", salida or "", re.S)
    if not m:
        return None
    try:
        f = json.loads(m.group(0))
        if not f.get("historico"):
            return None
        retro = bool(f.get("retro"))
        desde, hasta = str(f["desde"])[:10], str(f["hasta"])[:10]
        min_mag, mag_aprox = max(4.5, float(f.get("min_mag") or 4.5)), None
        if f.get("mag_aprox") is not None:
            mag_aprox = float(f["mag_aprox"])
            min_mag = max(4.5, mag_aprox - 0.4)  # la magnitud recordada es aproximada (USGS revisa 6.7 -> 6.6, etc.)
        pedida = desde
        if desde == hasta:  # el usuario habla en su hora local; USGS en UTC: ±1 día
            desde = (datetime.fromisoformat(desde) - timedelta(days=1)).date().isoformat()
            hasta = (datetime.fromisoformat(hasta) + timedelta(days=1)).date().isoformat()
        return {
            "desde": desde,
            "hasta": hasta,
            "fecha_pedida": pedida,
            "mag_aprox": mag_aprox,
            "min_mag": min_mag,
            "lugar": re.sub(r"[^\w\s'-]", "", str(f.get("lugar") or "")).strip()[:40],  # solo letras: va dentro de un ilike
            "limite": 10 if retro else max(1, min(int(f.get("limite") or 5), 10)),
            "retro": retro,
            "dias_antes": max(0, min(int(f.get("dias_antes") if f.get("dias_antes") is not None else 1), 7)),
        }
    except Exception:
        return None


def buscar_sismos_pasados(sb, f: dict):
    """Primero la base propia; si no hay datos (o el rango es anterior a la carga), USGS en vivo."""
    # Las fechas recientes (últimos 10 días) pueden no estar aún cargadas en la base propia: ir directo a USGS.
    reciente = f["hasta"] >= (datetime.now(timezone.utc) - timedelta(days=10)).date().isoformat()
    if f["desde"] >= HIST_INICIO and not reciente:
        q = (sb.table("sismos_historicos").select("fecha,mag,lugar,prof,lat,lon")
             .gte("fecha", f["desde"]).lte("fecha", f["hasta"] + "T23:59:59")
             .gte("mag", f["min_mag"]))
        if f["lugar"]:
            q = q.ilike("lugar", f"%{f['lugar']}%")
        filas = q.order("mag", desc=True).limit(f["limite"]).execute().data or []
        if filas:
            return filas, "📚 Fuente: base de datos propia (USGS, M4.5+ desde 2015)"
    try:
        r = requests.get(
            USGS_URL,
            params={"format": "geojson", "starttime": f["desde"],
                    "endtime": (datetime.fromisoformat(f["hasta"]) + timedelta(days=1)).date().isoformat(),  # endtime es exclusivo
                    "minmagnitude": f["min_mag"], "orderby": "magnitude", "limit": 300},
            timeout=40,
        )
        r.raise_for_status()
        filas = [x for x in (_feature_a_fila(e) for e in r.json().get("features", [])) if x]
        if f["lugar"]:
            filas = [x for x in filas if f["lugar"].lower() in (x["lugar"] or "").lower()]
        return filas[: f["limite"]], "🌐 Fuente: USGS en tiempo real (no estaba en la base propia)"
    except requests.RequestException:
        return [], "🌐 Fuente: USGS en tiempo real (no disponible ahora)"


def responder_historico(sb, texto_usuario: str, f: dict, memoria: list | None = None) -> str:
    filas, fuente = buscar_sismos_pasados(sb, f)
    datos = "\n".join(
        f"- {x['fecha'][:10]}: M{x['mag']} · {x.get('lugar')} · profundidad {x.get('prof')} km" for x in filas
    ) or "(sin resultados)"
    ficha = "\n".join(f"- {c['contenido']}" for c in recuperar_conocimiento(texto_usuario, sb))
    prompt = (
        "Eres un asistente que explica sismos pasados a ciudadanos sin conocimientos técnicos. Responde en español "
        "con SOLO etiquetas HTML de Telegram (<b>, <i>); PROHIBIDO Markdown o asteriscos; usa &lt; para el símbolo menor que. "
        "Usa EXCLUSIVAMENTE estos datos (no inventes fechas, magnitudes ni lugares). Si no hay resultados, dilo y sugiere "
        "ampliar fechas o bajar la magnitud. Presenta los sismos como lista (fecha, magnitud, lugar) y una frase de contexto. "
        f"Termina EXACTAMENTE con esta línea: {fuente}\n\n"
        + sn.REGLA_ANTI_INYECCION
        + f"Sismos encontrados:\n{sn.como_dato(datos, 'datos_externos', 3000)}\n"
        + (f"\nConocimiento de apoyo (opcional):\n{sn.como_dato(ficha, 'conocimiento', 2000)}\n" if ficha else "")
        + bloque_memoria(memoria or [])
        + "\nPregunta: " + sn.como_dato(texto_usuario, "pregunta_usuario") + sn.RECORDATORIO_FINAL
    )
    respuesta, errores = llamar_llm(prompt)
    if not respuesta:
        print(f"[llm] historico sin respuesta: {errores}", flush=True)
        respuesta = "⚠️ No pude redactar la respuesta ahora. Inténtalo de nuevo en un minuto.\n" + fuente
    return respuesta


def zona_del_sismo(lat, lon):
    """Zona de vigilancia cuya caja de destino contiene el epicentro (sin alias ni zonas «cercanas»)."""
    if lat is None or lon is None:
        return None
    for zona, d in ZONAS_T3.items():
        if bool(inbox(np.array([float(lat)]), np.array([float(lon)]), d["dest"])[0]):
            return zona
    return None


def construir_catalogo_en(t_eval: datetime):
    """Igual que construir_catalogo_t3 pero a una fecha pasada y sin tocar la caché en vivo (más lento: ~30 s)."""
    ini = t_eval - timedelta(seconds=W96)
    recientes = descargar_eventos_usgs(ini, t_eval, 4.0)
    historia, desde = [], t_eval - timedelta(days=HISTORIA_GK_DIAS)
    while desde < ini:
        hasta = min(desde + timedelta(days=TRAMO_HISTORIA_DIAS), ini)
        historia += descargar_eventos_usgs(desde, hasta, UMBRAL_MAINSHOCK_GK)
        desde = hasta
    eventos = sorted({e[0]: e for e in historia + recientes}.values(), key=lambda e: e[1])
    ts, lat, lon, dep, mag = _columnas(eventos)
    return Catalogo(ts, lat, lon, dep, mag), len(recientes)


def elegir_sismo(filas: list, f: dict) -> dict:
    """El sismo más parecido a lo pedido: magnitud más cercana a la recordada y, a igualdad, el de fecha más próxima."""
    pedida = datetime.fromisoformat(f.get("fecha_pedida") or f["desde"]).replace(tzinfo=timezone.utc)

    def distancia(x):
        t = datetime.fromisoformat(str(x["fecha"]).replace("Z", "+00:00"))
        t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
        dm = abs(float(x["mag"]) - f["mag_aprox"]) if f.get("mag_aprox") is not None else -float(x["mag"])
        return (round(dm, 1), abs((t - pedida).total_seconds()))
    return min(filas, key=distancia)


def analizar_retrospectivo(sb, f: dict) -> str:
    """Reconstruye las 96 h previas a un sismo pasado y dice si se habría activado la regla de alerta del proyecto."""
    filas, fuente = buscar_sismos_pasados(sb, f)
    if not filas:
        return ("No encontré ese sismo (" + f["desde"] + ", M" + str(f["min_mag"]) + "+). "
                "Dime fecha y lugar, o baja la magnitud.")
    sismo = elegir_sismo(filas, f)
    lat, lon = sismo.get("lat"), sismo.get("lon")
    zona = zona_del_sismo(lat, lon)
    lugar = sismo.get("lugar") or "lugar desconocido"
    cabecera = (f"🌍 <b>Sismo analizado:</b> M{sismo['mag']} · {lugar} · {str(sismo['fecha'])[:16].replace('T', ' ')} UTC "
                f"· profundidad {sismo.get('prof')} km\n\n")
    if not zona or zona not in artefacto["tasas_zona"]:
        return (cabecera + "📍 Ese epicentro no cae dentro de la caja de destino de ninguna de las zonas que vigilo, "
                "así que no tengo una zona con la que evaluarlo (no uso zonas «parecidas»).")
    t_sismo = datetime.fromisoformat(str(sismo["fecha"]).replace("Z", "+00:00"))
    if t_sismo.tzinfo is None:
        t_sismo = t_sismo.replace(tzinfo=timezone.utc)
    dias = int(f.get("dias_antes", 1))
    t_eval = t_sismo - timedelta(days=dias) - (timedelta(seconds=1) if dias == 0 else timedelta(0))
    cat, n_ventana = construir_catalogo_en(t_eval)
    v = features_vivas({zona: ZONAS_T3[zona]}, cat, int(t_eval.timestamp()))[zona]
    pred = calcular_prediccion(ConsultaRiesgo(
        zona=zona, loc200_n96_con=v["loc200_n96_con"], loc200_n96_sin45=v["loc200_n96_sin45"],
        loc500_n96_con=v["loc500_n96_con"], lat_n96_prof70_150=v["lat_n96_prof70_150"]))
    mult, prob, base = pred["multiplicador_riesgo"], pred["probabilidad_m65_7d"], pred["tasa_historica_7d"]
    estado, _, _ = describir_nivel_usuario(mult, prob_7d=prob, tasa_base=base, loc200_con=v["loc200_n96_con"],
                                           prof70_150=v["lat_n96_prof70_150"], loc500_con=v["loc500_n96_con"])
    activa = pred["alerta_enjambre"] and mult >= 2.0
    desde_v, hasta_v = t_eval - timedelta(seconds=W96), t_eval
    cuando = "justo antes del sismo" if dias == 0 else f"{dias} día(s) antes del sismo"
    veredicto = ("✅ <b>Sí se habría activado una alerta</b> (multiplicador ≥ 2× y enjambre de ≥ 3 sismos M4,0+ sin réplicas)."
                 if activa else
                 "❌ <b>No se habría activado una alerta.</b> La regla exige multiplicador ≥ 2× y un enjambre "
                 "(≥ 3 sismos M4,0+ sin réplicas a menos de 300 km, probabilidad ≥ 2,5 %).")
    aviso = ("" if float(sismo["mag"]) >= 6.5 else
             f"\n\nℹ️ Este sismo es M{sismo['mag']}: el modelo estima M6,5+, así que no es el caso que mide.")
    return (cabecera
            + f"📍 <b>Zona de vigilancia:</b> {zona} (el epicentro cae en su caja de destino)\n"
            + f"📅 <b>Evaluado:</b> {t_eval:%Y-%m-%d %H:%M} UTC ({cuando}); ventana de 96 h: "
              f"{desde_v:%Y-%m-%d %H:%M} → {hasta_v:%Y-%m-%d %H:%M} UTC\n\n"
            + "📊 <b>Lo que veía el sistema:</b>\n"
            + f"• Sismos cercanos (&lt;300 km, M4,0+ de 5–40 km): {v['loc200_n96_con']} "
              f"({v['loc200_n96_sin45']} sin réplicas)\n"
            + f"• Sismos en la región (&lt;500 km): {v['loc500_n96_con']}\n"
            + f"• Sismos de profundidad intermedia (70–150 km, regiones laterales): {v['lat_n96_prof70_150']}\n\n"
            + f"🚦 <b>Nivel:</b> {estado}\n"
            + f"⚠️ <b>Probabilidad de M6,5+ en 7 días:</b> {prob * 100:.2f}% (lo habitual: {base * 100:.2f}%) → <b>{mult}x</b>\n\n"
            + veredicto + aviso
            + "\n\n<i>Un solo caso no valida el modelo: estima riesgo relativo, no predice terremotos.</i>\n"
            + "📚 <i>Fuente: " + ("catálogo USGS en tiempo real" if "USGS" in fuente else "base propia + USGS") + f" ({n_ventana} sismos M4,0+ en la ventana)</i>")


def evaluar_zonas_db(sb) -> list:
    """Estado actual de cada zona (último /vigilar guardado en Supabase + modelo), ordenado por multiplicador."""
    evals = []
    for z in sb.table("zonas_sismicas").select("*").execute().data or []:
        nombre = z.get("zona")
        if nombre not in artefacto["tasas_zona"]:
            continue
        loc200_con = int(z.get("loc200_n96_con") or 0)
        loc200_sin45 = int(z.get("loc200_n96_sin45") or 0)
        loc500_con = int(z.get("loc500_n96_con") or 0)
        prof70_150 = int(z.get("lat_n96_prof70_150") or 0)
        pred = calcular_prediccion(ConsultaRiesgo(
            zona=nombre, loc200_n96_con=loc200_con, loc200_n96_sin45=loc200_sin45,
            loc500_n96_con=loc500_con, lat_n96_prof70_150=prof70_150))
        prob, base, mult = pred["probabilidad_m65_7d"], pred["tasa_historica_7d"], pred["multiplicador_riesgo"]
        estado, frec, _ = describir_nivel_usuario(mult, prob_7d=prob, tasa_base=base, loc200_con=loc200_con,
                                                  prof70_150=prof70_150, loc500_con=loc500_con)
        evals.append({"zona": nombre, "prob": prob, "base": base, "mult": mult, "estado": estado, "frec": frec,
                      "loc200": loc200_con, "sin45": loc200_sin45, "loc500": loc500_con, "prof70": prof70_150,
                      "actualizado": z.get("actualizado_en")})
    evals.sort(key=lambda e: (e["mult"], e["sin45"], e["loc200"]), reverse=True)
    return evals


def _linea_zona_llm(e: dict) -> str:
    return (f"- {e['zona']}: estado={e['estado']}, prob_7d={e['prob'] * 100:.2f}%, "
            f"habitual_7d={e['base'] * 100:.2f}% ({e['frec']}), multiplicador={e['mult']}x, "
            f"sismos_cercanos_300km={e['loc200']} ({e['sin45']} sin réplicas y {max(0, e['loc200'] - e['sin45'])} réplicas), "
            f"sismos_regionales_500km={e['loc500']} (incluye los de 300 km; {max(0, e['loc500'] - e['loc200'])} están en el rango 300–500 km), "
            f"sismos_prof_intermedia_70_150km_regiones_laterales={e['prof70']}")


PROMPT_DETALLE = (
    "Eres un asistente que explica el riesgo sísmico a ciudadanos sin conocimientos técnicos. "
    "Responde en español claro usando EXCLUSIVAMENTE etiquetas HTML de Telegram (<b>negrita</b> e <i>cursiva</i>). "
    "PROHIBIDO usar asteriscos (*) o Markdown. Si escribes símbolos menor que, usa &lt;.\n\n"
    "REGLA CRÍTICA DE HONESTIDAD: Si 'sismos_cercanos_300km' es 0, NUNCA digas que hay un enjambre sísmico activo; "
    "explica que no hay temblores cercanos y que la variación se debe únicamente a sismos de profundidad intermedia, a actividad regional o al cálculo estadístico del modelo. "
    "NUNCA llames «profundos» a los sismos de 70–150 km: son de profundidad intermedia.\n\n"
    "Usa EXACTAMENTE esta estructura línea por línea (dejando una línea en blanco entre bloques):\n"
    "📍 <b>Zona analizada:</b> [Nombre exacto de la zona]\n"
    "🚦 <b>Nivel de actividad actual:</b> [Copia exactamente el 'estado' proporcionado en los datos]\n"
    "⚠️ <b>Probabilidad de terremoto fuerte (M6.5+ esta semana):</b> <b>[prob_7d]</b> — En esta zona lo habitual en una semana tranquila es [habitual_7d] ([equivalencia en semanas]), por lo que hoy está a <b>[multiplicador]x</b> de su nivel normal.\n"
    "📊 <b>¿En qué se basa este resultado? (últimas 96 horas):</b>\n"
    "• Sismos cercanos (&lt;300 km, M4,0+ de 5–40 km): [sismos_cercanos_300km] (de ellos [sin réplicas] no son réplicas)\n"
    "• Sismos en la región (&lt;500 km, incluye los cercanos): [sismos_regionales_500km] — si los cercanos son 0, aclara que esos sismos están en el rango de 300–500 km, no a menos de 300 km\n"
    "• Sismos de profundidad intermedia (M4,0+ a 70–150 km, en las regiones de vigilancia de la zona): [sismos_prof_intermedia_70_150km_regiones_laterales]\n"
    "💡 <b>En palabras simples:</b> [1 o 2 frases muy claras y coherentes con los números reales]\n\n"
)

PROMPT_BREVE = (
    "Eres un asistente de riesgo sísmico para público general de España y Latinoamérica. Responde en español, SOLO con "
    "etiquetas HTML de Telegram (<b>, <i>); PROHIBIDO Markdown o asteriscos; usa &lt; para el símbolo menor que.\n"
    "Contesta EXACTAMENTE lo que pregunta, en 1 a 5 líneas, sin plantillas, sin encabezados y sin repetir la pregunta.\n"
    "ESTILO: empieza por la respuesta o conclusión en una frase; tono cercano, tranquilo y de tú, sin alarmar ni minimizar; "
    "sin jerga (no digas «multiplicador», «M6.5+», «loc200»: di «terremoto fuerte», «más activa de lo normal»); usa los nombres de zona "
    "como los entiende cualquiera (México y Centroamérica, no «Mexico/Centroam»). Si preguntan algo sin relación con los sismos "
    "o algo personal, responde en una línea amable y redirige a lo que sí sabes (cómo está un país o ciudad, el último terremoto, qué hacer). "
    "Si piden predecir cuándo ocurrirá un sismo, explica con calidez que nadie puede y ofrece lo que sí puedes decir.\n"
    "Reglas: (1) «riesgo ahora» significa un multiplicador alto respecto a la normalidad de la zona con actividad real, "
    "NO la probabilidad absoluta, que es alta por naturaleza en algunas zonas aunque hoy estén tranquilas. "
    "(2) Si 'sismos_cercanos_300km' es 0 no hables de enjambre. (3) Los de 70–150 km son de profundidad intermedia, "
    "no «profundos». (4) Si lo que pide no se puede responder con estos datos (hora exacta de un terremoto, predecir una fecha), "
    "dilo en una línea. (5) No inventes datos que no estén abajo.\n\n"
    "Datos calculados (ordenados de mayor a menor multiplicador):\n"
)


def procesar_consulta_telegram(tg_token: str, chat_id: str, texto_usuario: str, msg_id: int | None,
                               pais_forzado: str | None = None, remitente: str = ""):
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    memoria = leer_memoria(sb, chat_id)

    def responder(texto_resp: str, tipo: str, botones: list | None = None) -> None:
        enviar_respuesta_tg(tg_token, chat_id, msg_id, texto_resp, botones)
        guardar_memoria(sb, chat_id, "usuario", texto_usuario, tipo)
        guardar_memoria(sb, chat_id, "bot", texto_resp, tipo)

    cobrada = False
    pausada = False

    def cobrar() -> bool:
        """Descuenta UNA pregunta con IA por mensaje (idempotente). False si ya no le quedan."""
        nonlocal cobrada, pausada
        if cobrada:
            return True
        if not cu.es_admin(chat_id) and not cu.ia_disponible(sb):
            pausada = True  # tope diario global: no es culpa del usuario, no se le descuenta nada
            return False
        cobrada = cu.consumir(sb, chat_id, remitente)
        if cobrada and cu.tope_recien_alcanzado(sb):
            admin = os.getenv("TELEGRAM_CHAT_ID", "").strip()
            if admin:
                enviar_respuesta_tg(tg_token, admin, None, f"⚠️ Se alcanzó el tope diario de preguntas con IA ({cu.LIMITE_DIARIO}). "
                                    "La IA queda en pausa hasta mañana (UTC). Puedes subirlo con IA_LIMITE_DIARIO en Render.", None)
        return cobrada

    def reembolsar() -> None:
        """La IA falló y el usuario no recibió respuesta: no se le descuenta la pregunta."""
        nonlocal cobrada
        if cobrada:
            cu.devolver(sb, chat_id)
            cobrada = False

    def extra_con_cupo(pregunta: str, evento: str):
        """Búsqueda web de víctimas/daños: cuesta una pregunta, que se devuelve si no hubo respuesta."""
        era_nueva = not cobrada
        if not cobrar():
            return None
        resultado = buscar_extra_web(pregunta, evento)
        if resultado is None and era_nueva:
            reembolsar()
        return resultado

    def sin_cupo() -> None:
        texto_c, botones_c = cu.mensaje_pausa_global() if pausada else cu.mensaje_sin_cupo(sb, chat_id)
        responder(texto_c, "cuota", botones_c)

    def con_nota(texto_resp: str, ia: bool = False) -> str:
        """Pie de la respuesta: aviso de que la redactó una IA (solo si la redactó, no si la armó el código) y cupo restante."""
        pie_ia = br.PIE_IA if ia and not texto_resp.lstrip().startswith("⚠️") else ""
        return texto_resp + pie_ia + (cu.nota_restantes(sb, chat_id) if cobrada else "")

    texto = texto_usuario.strip()
    nombres = list(artefacto["tasas_zona"].keys())
    cmd, _, arg = texto.partition(" ")
    cmd = cmd.lower().split("@")[0]
    if cmd == "/zona" and arg:
        texto, cmd = arg.strip(), ""  # «/zona Chile» = preguntar por esa zona
    elif cmd in ("/riesgo", "/top"):
        cmd = "ranking"
    elif cmd in ("/ayuda", "/help"):
        responder(br.construir_ayuda(), "ayuda")
        return
    elif cmd == "/zonas":
        responder(br.construir_lista_zonas(nombres), "ayuda")
        return
    elif cmd == "/zona":
        responder("Dime la zona: por ejemplo <b>/zona Chile</b>. Con /zonas ves la lista.", "ayuda")
        return
    elif cmd == "/privacidad":
        responder(("🔒 <b>Tu privacidad</b>\n"
                   "Guardo lo mínimo: tus mensajes al bot se borran solos a los <b>7 días</b>, y el texto de tus preguntas con IA "
                   "puede enviarse a OpenAI o Google para redactar la respuesta (evita escribir datos personales). "
                   "No vendo datos ni hago publicidad. Eres mayor de 14 años al usar el bot.\n\n"
                   "📄 <a href=\"https://ultimo-modulo.vercel.app/privacidad.html\">Aviso de privacidad</a> · "
                   "<a href=\"https://ultimo-modulo.vercel.app/terminos.html\">Términos de uso</a>\n"
                   "✉️ Contacto: Giancarlo_2810@hotmail.com\n\n"
                   "Con /borrarmisdatos borro lo que guardo de ti."), "privacidad")
        return
    elif cmd == "/cancelar":
        responder("Listo, no borré nada.", "privacidad")
        return
    elif cmd == "/borrarmisdatos":
        if arg.strip().lower() != "confirmar":
            responder("🧹 <b>¿Borro tus datos?</b>\nElimino tu historial de conversación, tu país guardado, el enlace de este chat con tu "
                      "cuenta web y tu nombre del cupo. Tu cuenta web, si la tienes, se elimina desde la web («Eliminar mi cuenta»). "
                      "El contador de preguntas con IA se conserva para evitar abusos.", "privacidad",
                      [[{"text": "Sí, borrar", "callback_data": "priv:borrar"}, {"text": "Cancelar", "callback_data": "priv:no"}]])
            return
        borrar_datos_chat(sb, chat_id)
        # no se usa responder(): guardaría de nuevo esta conversación justo después de borrarla
        enviar_respuesta_tg(tg_token, chat_id, msg_id, "🧹 Listo: borré tu historial, tu país y el enlace de este chat con tu cuenta web. "
                            "Si quieres eliminar también tu cuenta web, hazlo desde la web (pie de página, «Eliminar mi cuenta»).", None)
        return
    elif cmd == "/cuota":
        texto_c, botones_c = cu.mensaje_estado(sb, chat_id)
        responder(texto_c, "cuota", botones_c)
        return
    elif cmd == "/pedirmas":
        if cu.es_admin(chat_id):
            responder("Eres administrador: no tienes límite de preguntas.", "cuota")
            return
        fila = cu.pedir_mas(sb, chat_id, remitente)
        admin = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        if fila["ya_pendiente"]:
            responder("⏳ Tu solicitud ya está pendiente. Te aviso apenas la revisen.", "cuota")
        elif not admin:
            responder("Ahora mismo no puedo tramitar la solicitud. Inténtalo más tarde.", "cuota")
        else:
            texto_a, botones_a = cu.solicitud_para_admin(fila)
            enviar_respuesta_tg(tg_token, admin, None, texto_a, botones_a)
            responder("📩 Listo: le pedí al administrador que apruebe más preguntas. Te aviso en cuanto responda.", "cuota")
        return
    elif cmd == "/admin":  # botones de aprobación; solo el chat del administrador
        if not cu.es_admin(chat_id):
            return
        decision, _, objetivo = arg.partition(" ")
        fila = cu.resolver(sb, objetivo.strip(), decision == "ok")
        if fila is None:
            enviar_respuesta_tg(tg_token, chat_id, msg_id, "Esa solicitud ya estaba resuelta.", None)
        elif decision == "ok":
            enviar_respuesta_tg(tg_token, chat_id, msg_id, f"✅ Aprobadas {cu.BLOQUE} preguntas más para {html.escape(str(fila.get('nombre') or objetivo))}.", None)
            enviar_respuesta_tg(tg_token, objetivo.strip(), None, f"✅ ¡Aprobado! Te di {cu.BLOQUE} preguntas más con IA.", None)
        else:
            enviar_respuesta_tg(tg_token, chat_id, msg_id, f"❌ Rechazada la solicitud de {html.escape(str(fila.get('nombre') or objetivo))}.", None)
            enviar_respuesta_tg(tg_token, objetivo.strip(), None,
                                "Por ahora no pude darte más preguntas con IA. Lo demás sigue disponible: países, ciudades, últimos terremotos y qué hacer.", None)
        return
    elif cmd == "/detalle":  # botón «Ver detalle»: explicación en palabras simples, armada por código
        e = next((x for x in evaluar_zonas_db(sb) if x["zona"] == arg.strip()), None)
        if e:
            texto_d, botones_d = br.construir_detalle_zona(e)
            responder(texto_d, "riesgo", botones_d)
        else:
            responder("No encuentro esa zona ahora mismo. Escribe un país o ciudad y te cuento cómo está.", "ayuda")
        return

    if br.es_pregunta_funcionamiento(texto):  # «¿qué directrices tienes?»: se declina por código, sin describir el prompt ni gastar IA
        texto_f, botones_f = br.construir_funcionamiento()
        responder(texto_f, "funcionamiento", botones_f)
        return
    if (memoria and memoria[-1].get("tipo") == "funcionamiento" and br.es_mas_detalle(texto)) or texto == "/reglas":
        responder(br.construir_funcionamiento_detalle(), "funcionamiento")
        return
    if br.es_ayuda(texto):  # «hola», «¿qué te puedo preguntar?»: el menú, no una respuesta del LLM
        responder(br.construir_ayuda(), "ayuda")
        return

    # 0) Preguntas por país (últimos terremotos, hace cuánto, qué hacer) y «mi país»: USGS en vivo, sin LLM
    ultima = memoria[-1] if memoria else {}
    clave_pais = bp.detectar_pais(arg) if cmd == "/pais" else None
    if cmd == "paismenu" or (cmd == "/pais" and not clave_pais):
        texto_p, botones_p = bp.pedir_pais()
        responder(texto_p, "pais_menu", botones_p)  # tipo distinto de "pais_pregunta": aquí no hay una pregunta real pendiente que repetir
        return
    if not clave_pais and ultima.get("tipo") in ("pais_pregunta", "pais_menu") and len(texto.split()) <= 3:
        clave_pais = bp.detectar_pais(texto)  # contestó con el nombre del país
    if clave_pais:
        guardar_pais(sb, chat_id, clave_pais)
        previa = memoria[-2]["texto"] if ultima.get("tipo") == "pais_pregunta" and len(memoria) >= 2 else ""
        if previa:  # repetir la pregunta que dejó pendiente, ya con el país
            procesar_consulta_telegram(tg_token, chat_id, previa, msg_id, pais_forzado=clave_pais)
        else:
            responder(f"✅ Listo: tu país es <b>{bp.etiqueta(clave_pais)}</b>. Prueba «¿cuál fue el último terremoto en mi país?»", "pais",
                      [[{"text": "Último terremoto", "callback_data": f"ult:{clave_pais}:1"},
                        {"text": "⏱️ Hace cuánto", "callback_data": f"hc:{clave_pais}"}]])
        return
    r_pais = bp.resolver(texto, pais_forzado or leer_pais(sb, chat_id), ultima.get("tipo", ""),
                         extra_con_cupo,
                         lambda: evaluar_zonas_db(sb))
    if r_pais:
        if r_pais["tipo"] in ("pais_ultimos", "pais_hace_cuanto"):
            msg_id = enviar_progreso_tg(tg_token, chat_id, "🌐 Consultando USGS...", msg_id=msg_id)
        texto_p, botones_p = r_pais["resp"]
        responder(texto_p, r_pais["tipo"], botones_p)
        return

    # 1) Preguntas frecuentes: respuesta corta armada por código (sin LLM)
    pasado = bool(PALABRAS_HIST.search(texto) or PALABRAS_RETRO.search(texto))
    if cmd == "ranking" or (not pasado and br.es_lista_zonas(texto)):
        if cmd != "ranking":
            responder(br.construir_lista_zonas(nombres), "ayuda")
            return
    if cmd == "ranking" or (not pasado and br.es_ranking(texto)):
        texto_r, botones = br.construir_ranking(evaluar_zonas_db(sb))
        responder(texto_r, "riesgo", botones)
        return

    # 2) Sismos pasados y análisis retrospectivo (con memoria para «ese sismo», «¿y en Chile?»)
    if (PALABRAS_HIST.search(texto) or PALABRAS_RETRO.search(texto) or es_seguimiento(texto, memoria)) and not cobrar():
        sin_cupo()  # esta ruta usa IA
        return
    filtros = extraer_filtros_historicos(texto, memoria)
    if filtros and filtros.get("retro"):
        msg_id = enviar_progreso_tg(tg_token, chat_id,
                                    "🕰️ Buscando ese sismo y reconstruyendo las 96 h previas (puede tardar ~30 s)...", msg_id=msg_id)
        try:
            resp = analizar_retrospectivo(sb, filtros)
        except Exception as e:
            print(f"[retro] {type(e).__name__}: {e}", flush=True)
            resp = "⚠️ No pude reconstruir ese análisis ahora (USGS no respondió a tiempo). Inténtalo de nuevo en un minuto."
        responder(con_nota(resp), "retro")
        return
    if filtros:
        resp_h = responder_historico(sb, texto, filtros, memoria)
        if "No pude redactar la respuesta ahora" in resp_h:
            reembolsar()
        responder(con_nota(resp_h, ia=True), "historico")
        return

    # 3) Una zona concreta: 3 líneas con botón de detalle (o detalle completo si lo pide)
    evals = evaluar_zonas_db(sb)
    zonas_citadas = br.detectar_zonas(texto, nombres) if len(texto) < 120 else []
    detalle = br.quiere_detalle(texto)
    if len(zonas_citadas) > 1:
        texto_a, botones = br.construir_ambiguo(zonas_citadas)
        responder(texto_a, "riesgo", botones)
        return
    if len(zonas_citadas) == 1 and not detalle and br.pregunta_estado(texto):
        e = next((x for x in evals if x["zona"] == zonas_citadas[0]), None)
        if e:
            texto_z, botones = br.construir_zona_breve(e)
            responder(texto_z, "riesgo", botones)
            return

    # 4) Resto: respuesta breve con el LLM (o detalle completo si lo pide)
    if not (os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("OPENAI_API_KEY", "").strip()):
        responder("Falta configurar OPENAI_API_KEY o GEMINI_API_KEY en Render.", "riesgo")
        return
    if not cobrar():
        sin_cupo()
        return
    msg_id = enviar_progreso_tg(tg_token, chat_id, "🧠 Redactando la respuesta...", msg_id=msg_id)
    contexto_rag = recuperar_conocimiento(texto, sb)
    bloque_rag = ""
    if contexto_rag:
        bloque_rag = (
            "\n\nConocimiento de apoyo (úsalo SOLO si ayuda a explicar un concepto o dar consejos de seguridad; "
            "no inventes nada fuera de esto y de los datos; si lo usas, añade al final una línea 📚 <i>Fuente: base de conocimiento</i>):\n"
            + sn.como_dato("\n".join(f"- {f['contenido']}" for f in contexto_rag), "conocimiento", 2500)
        )
    if len(zonas_citadas) == 1 and detalle:  # detalle de UNA zona: solo sus datos
        datos = [_linea_zona_llm(e) for e in evals if e["zona"] == zonas_citadas[0]]
        base = PROMPT_DETALLE
    else:
        datos = [_linea_zona_llm(e) for e in evals]
        base = PROMPT_BREVE
    prompt = (base + sn.REGLA_ANTI_INYECCION + "\n".join(datos) + bloque_rag + bloque_memoria(memoria)
              + "\n\nPregunta del usuario: " + sn.como_dato(texto, "pregunta_usuario") + sn.RECORDATORIO_FINAL)
    respuesta, errores = llamar_llm(prompt)
    if not respuesta:
        print(f"[llm] sin respuesta: {errores}", flush=True)  # el detalle técnico va al log, no al usuario
        reembolsar()
        respuesta = ("⚠️ Ahora mismo no puedo responder a eso. Inténtalo de nuevo en un minuto, "
                     "o prueba con el nombre de un país o ciudad.")
    botones = ([[{"text": "Top de hoy", "callback_data": "top"}, {"text": "❓ Qué puedo preguntar", "callback_data": "ayuda"}]]
               if base is PROMPT_BREVE else None)
    responder(con_nota(respuesta, ia=True), "riesgo", botones)


RAG_DIR = Path(__file__).resolve().parent.parent / "rag" / "conocimiento"
EMBED_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-001:embedContent"


def generar_embedding(texto: str, tarea: str) -> list:
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    if openai_key and os.getenv("RAG_EMBEDDINGS", "gemini").lower() == "openai":  # mismo proveedor para indexar y consultar (768 dim); reindexar si se cambia
        r = requests.post(
            "https://api.openai.com/v1/embeddings",
            headers={"Authorization": f"Bearer {openai_key}"},
            json={
                "model": os.getenv("OPENAI_EMBED_MODEL", "text-embedding-3-small"),
                "input": texto[:8000],
                "dimensions": 768,
            },
            timeout=30,
        )
        if not r.ok:
            raise RuntimeError(f"embeddings openai {r.status_code}: {r.text[:200]}")
        return r.json()["data"][0]["embedding"]
    r = requests.post(
        EMBED_URL,
        params={"key": os.environ["GEMINI_API_KEY"]},
        json={
            "content": {"parts": [{"text": texto[:8000]}]},
            "taskType": tarea,
            "outputDimensionality": 768,
        },
        timeout=30,
    )
    if not r.ok:
        raise RuntimeError(f"embeddings gemini {r.status_code}: {r.text[:200]}")
    return r.json()["embedding"]["values"]


def recuperar_conocimiento(pregunta: str, sb, k: int = 3, min_similitud: float = 0.55) -> list:
    """RAG: devuelve los fragmentos de la base de conocimiento más cercanos a la pregunta."""
    try:
        vec = generar_embedding(pregunta, "RETRIEVAL_QUERY")
        filas = sb.rpc("buscar_conocimiento", {"query_embedding": vec, "match_count": k}).execute().data or []
        return [f for f in filas if f.get("similitud", 0) >= min_similitud]
    except Exception:
        return []  # sin RAG el bot sigue funcionando con los datos en vivo


@app.api_route("/rag/ingestar", methods=["GET", "POST"])
def ingestar_conocimiento(key: str = Query(default="")):
    _exigir_clave_cron(key)
    try:
        return _ingestar()
    except Exception as e:
        print(f"[rag] {type(e).__name__}: {e}", flush=True)
        return {"error": f"{type(e).__name__}: {e}"[:400]}


def _ingestar():
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    total = 0
    for md in sorted(RAG_DIR.glob("*.md")):
        for trozo in re.split(r"^## ", md.read_text(encoding="utf-8"), flags=re.M)[1:]:
            titulo, _, cuerpo = trozo.partition("\n")
            contenido = f"{titulo.strip()}: {cuerpo.strip()}"
            sb.table("conocimiento").upsert(
                {
                    "fuente": md.name,
                    "titulo": titulo.strip(),
                    "contenido": contenido,
                    "embedding": generar_embedding(contenido, "RETRIEVAL_DOCUMENT"),
                },
                on_conflict="fuente,titulo",
            ).execute()
            total += 1
    return {"fragmentos_indexados": total}


def vincular_telegram(tg_token: str, chat_id: str, codigo: str) -> None:
    if codigo:
        sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
        r = sb.table("vinculos_telegram").update({"chat_id": chat_id}).eq("codigo", codigo).execute()
        ok = bool(r.data)
        texto = ("✅ Telegram vinculado. Recibirás aquí tus alertas sísmicas. "
                 "También puedes preguntarme por cualquier zona.") if ok else                 "⚠️ Código no válido. Genera uno nuevo en el panel web."
    else:
        texto = ("👋 <b>¡Hola! Soy un bot con inteligencia artificial: tu asistente sísmico.</b>\n"
                 "Te cuento cómo está la actividad sísmica en tu país o ciudad, cuál fue el último terremoto y qué hacer ante un sismo. "
                 "No predigo cuándo ocurrirá uno (nadie puede): te digo si la actividad está dentro de lo normal.\n\n"
                 "👇 Empieza por aquí, o escríbeme un país o una ciudad (por ejemplo «Madrid» o «Lima»).\n"
                 "🔔 Si quieres recibir alertas, vincula este chat desde la web: https://ultimo-modulo.vercel.app\n\n"
                 "🔒 Al usar el bot aceptas el aviso de privacidad y los términos (ver /privacidad). Eliges tú: /borrarmisdatos borra lo que guardo de ti.")
    botones = [[{"text": "📍 Elegir mi país", "callback_data": "paismenu"}],
               [{"text": "🛟 Qué hacer ante un sismo", "callback_data": "seg:todo"},
                {"text": "📊 Cómo está el mundo", "callback_data": "top"}]]
    requests.post(f"https://api.telegram.org/bot{tg_token}/sendMessage",
                  json={"chat_id": chat_id, "text": texto, "parse_mode": "HTML", "reply_markup": {"inline_keyboard": botones}},
                  timeout=15)


class ConfirmarAlerta(BaseModel):
    accion: str  # "crear" | "borrar"
    zona: str


def _texto_umbral(u: float) -> str:
    if u <= 0.5:
        return "casi siempre (modo prueba)"
    if u < 1.3:
        return "en cuanto suba por encima de lo habitual"
    if abs(u - 2) < 0.05:
        return "cuando la actividad llegue al doble de lo normal"
    return f"cuando la actividad llegue a {str(round(u, 1)).replace('.', ',')} veces lo normal"


@app.post("/alertas/confirmar")
def confirmar_alerta(body: ConfirmarAlerta, request: Request):
    """La web llama aquí tras crear/borrar una alerta: manda la confirmación al Telegram del usuario.
    El usuario se identifica con su sesión (JWT de Supabase); el texto sale de la base, no de lo que diga el cliente."""
    token = (request.headers.get("authorization") or "").removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Falta la sesión")
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    try:
        user = sb.auth.get_user(token).user
    except Exception:
        raise HTTPException(status_code=401, detail="Sesión no válida")
    if not user or body.zona not in artefacto["tasas_zona"] or body.accion not in ("crear", "borrar"):
        raise HTTPException(status_code=400, detail="Solicitud no válida")
    filas = sb.table("vinculos_telegram").select("chat_id").eq("user_id", user.id).execute().data or []
    chat_id = filas[0].get("chat_id") if filas else None
    if not chat_id:
        return {"enviado": False, "motivo": "sin_telegram"}
    nombre = br.nombre_llano(body.zona)
    if body.accion == "borrar":
        texto = f"🔕 <b>Alerta desactivada</b>\nYa no te avisaré sobre <b>{nombre}</b>. Puedes volver a activarla en la web cuando quieras."
        botones = None
    else:
        alertas = (sb.table("alertas_usuario").select("umbral_multiplicador").eq("user_id", user.id)
                   .eq("zona", body.zona).execute().data or [])
        if not alertas:
            return {"enviado": False, "motivo": "sin_alerta"}
        umbral = float(alertas[-1]["umbral_multiplicador"])
        e = next((x for x in evaluar_zonas_db(sb) if x["zona"] == body.zona), None)
        ahora = f"\n\nAhora mismo: {br.nivel_llano(e)[0]} {br.nivel_llano(e)[1].lower()}" if e else ""
        texto = (f"🔔 <b>Alerta activada</b>\n📍 {nombre}\n"
                 f"Te escribiré aquí {_texto_umbral(umbral)}.{ahora}\n\n"
                 "Puedes quitarla o cambiarla cuando quieras desde la web.")
        botones = [[{"text": "Ver cómo está ahora", "callback_data": f"det:{body.zona}"[:64]},
                    {"text": "🛟 Qué hacer", "callback_data": "seg:todo"}]]
    tg_token = os.environ["TELEGRAM_BOT_TOKEN"]
    r = requests.post(f"https://api.telegram.org/bot{tg_token}/sendMessage", timeout=15,
                      json={"chat_id": chat_id, "text": texto, "parse_mode": "HTML",
                            **({"reply_markup": {"inline_keyboard": botones}} if botones else {})})
    return {"enviado": bool(r.ok), "motivo": "" if r.ok else "telegram"}


@app.post("/cuenta/eliminar")
def eliminar_cuenta(request: Request):
    """Derecho de supresión desde la web: borra la cuenta (y por cascada alertas y vínculo con Telegram) y los datos del
    chat vinculado (conversaciones, país, nombre en el cupo). Se identifica con la sesión de Supabase del propio usuario."""
    token = (request.headers.get("authorization") or "").removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Falta la sesión")
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    try:
        user = sb.auth.get_user(token).user
    except Exception:
        raise HTTPException(status_code=401, detail="Sesión no válida")
    if not user:
        raise HTTPException(status_code=401, detail="Sesión no válida")
    filas = sb.table("vinculos_telegram").select("chat_id").eq("user_id", user.id).execute().data or []
    chat_id = filas[0].get("chat_id") if filas else None
    if chat_id:
        borrar_datos_chat(sb, chat_id)
    try:
        sb.auth.admin.delete_user(user.id)  # ON DELETE CASCADE elimina alertas_usuario y vinculos_telegram
    except Exception as e:
        print(f"[privacidad] no pude eliminar la cuenta: {type(e).__name__}", flush=True)
        raise HTTPException(status_code=500, detail="No se pudo eliminar la cuenta")
    return {"eliminada": True}


@app.get("/bot-info")
def bot_info():
    r = requests.get(f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/getMe", timeout=10)
    return {"username": r.json().get("result", {}).get("username", "")}


# ── Seguridad del webhook ──────────────────────────────────────────────────────────────────────────
# 1) Firma: Telegram reenvía el `secret_token` con el que se registró el webhook en la cabecera
#    X-Telegram-Bot-Api-Secret-Token. Si TELEGRAM_WEBHOOK_SECRET existe, sin esa cabecera se responde 403.
# 2) Límite por chat: evita que alguien gaste los créditos de IA o inunde el bot (en memoria; se reinicia con el servicio).
LIMITE_POR_MINUTO = int(os.getenv("BOT_LIMITE_POR_MINUTO", "15"))
LIMITE_POR_HORA = int(os.getenv("BOT_LIMITE_POR_HORA", "120"))
_USO_CHATS: dict = {}  # chat_id -> {"t": [instantes], "avisado": bool}


def _firma_webhook_valida(request: Request) -> bool:
    esperado = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")
    if not esperado:
        return True  # sin secreto configurado el webhook queda abierto (ver _avisos_seguridad)
    dado = request.headers.get("x-telegram-bot-api-secret-token", "")
    return hmac.compare_digest(dado.encode(), esperado.encode())


def _limite_chat(chat_id: str, ahora: float | None = None) -> str:
    """'ok' si puede seguir; 'aviso' la primera vez que se pasa del límite (se le avisa una vez); 'silencio' después."""
    import time
    ahora = time.time() if ahora is None else ahora
    if len(_USO_CHATS) > 5000:  # no crecer sin límite
        _USO_CHATS.clear()
    uso = _USO_CHATS.setdefault(chat_id, {"t": [], "avisado": False})
    uso["t"] = [t for t in uso["t"] if ahora - t < 3600]
    ultimo_minuto = sum(1 for t in uso["t"] if ahora - t < 60)
    if ultimo_minuto >= LIMITE_POR_MINUTO or len(uso["t"]) >= LIMITE_POR_HORA:
        if uso["avisado"]:
            return "silencio"
        uso["avisado"] = True
        return "aviso"
    uso["avisado"] = False
    uso["t"].append(ahora)
    return "ok"


def _nombre_remitente(usuario: dict | None) -> str:
    """«Nombre (@usuario)» tal como lo manda Telegram; sirve para que el admin sepa quién pide más preguntas."""
    u = usuario or {}
    nombre = " ".join(x for x in (u.get("first_name"), u.get("last_name")) if x).strip()
    return (nombre + (f" (@{u['username']})" if u.get("username") else "")).strip()[:80]


def _avisos_seguridad() -> None:
    faltan = [n for n in ("CRON_SECRET", "TELEGRAM_WEBHOOK_SECRET", "MCP_AUTH_TOKEN") if not os.getenv(n, "").strip()]
    if faltan:
        print(f"[seguridad] AVISO: sin definir {', '.join(faltan)}: los endpoints correspondientes están sin protección "
              "(ver .env.example y README).", flush=True)


_avisos_seguridad()


def _frenar_si_abusa(tg_token: str, chat_id: str) -> bool:
    """True si hay que ignorar el mensaje por exceso de uso (avisa una sola vez)."""
    estado = _limite_chat(chat_id)
    if estado == "ok":
        return False
    if estado == "aviso":
        try:
            requests.post(f"https://api.telegram.org/bot{tg_token}/sendMessage", timeout=10, json={
                "chat_id": chat_id,
                "text": "⏳ Vas muy rápido y no quiero saturarme. Espera un minuto y sigo contigo."})
        except Exception:
            pass
    return True


@app.post("/telegram-webhook")
def telegram_webhook(update: dict, background_tasks: BackgroundTasks, request: Request):
    if not _firma_webhook_valida(request):
        raise HTTPException(status_code=403, detail="Firma no válida")
    cb = update.get("callback_query")
    if cb:  # pulsación de un botón en línea
        tg_token = os.environ["TELEGRAM_BOT_TOKEN"]
        chat_id = str(((cb.get("message") or {}).get("chat") or {}).get("id", ""))
        dato = str(cb.get("data") or "")
        try:
            requests.post(f"https://api.telegram.org/bot{tg_token}/answerCallbackQuery",
                          json={"callback_query_id": cb.get("id")}, timeout=5)
        except Exception:
            pass
        if not chat_id or _frenar_si_abusa(tg_token, chat_id):
            return {"ok": True}
        if dato == "top":
            texto_cb = "/riesgo"
        elif dato.startswith("det:"):
            texto_cb = f"/detalle {dato[4:]}"
        elif dato == "ayuda":
            texto_cb = "/ayuda"
        elif dato.startswith("zona:"):
            texto_cb = f"/zona {dato[5:]}"
        elif dato.startswith("pais:"):
            texto_cb = f"/pais {dato[5:]}"
        elif dato == "paismenu":
            texto_cb = "paismenu"
        elif dato.startswith("ult:"):
            _, _, resto = dato.partition(":")
            texto_cb = "/ultimos " + resto.replace(":", " ")
        elif dato.startswith("hc:"):
            texto_cb = f"/hacecuanto {dato[3:]}"
        elif dato.startswith("seg:"):
            texto_cb = "/seguridad" + ("" if dato[4:] == "todo" else f" {dato[4:]}")
        elif dato == "cuota:pedir":
            texto_cb = "/pedirmas"
        elif dato == "func:mas":
            texto_cb = "/reglas"
        elif dato == "priv:borrar":
            texto_cb = "/borrarmisdatos confirmar"
        elif dato == "priv:no":
            texto_cb = "/cancelar"
        elif dato.startswith("adm:") and dato.count(":") == 2:  # aprobar/rechazar: solo lo atiende el chat del admin
            texto_cb = "/admin " + dato[4:].replace(":", " ", 1)
        else:
            return {"ok": True}
        msg_id = enviar_progreso_tg(tg_token, chat_id, "⏳ Un momento...")
        background_tasks.add_task(procesar_consulta_telegram, tg_token, chat_id, texto_cb, msg_id,
                                  None, _nombre_remitente(cb.get("from")))
        return {"ok": True}

    message = update.get("message") or {}
    chat_id = str((message.get("chat") or {}).get("id", ""))
    texto_usuario = (message.get("text") or "").strip()

    if not texto_usuario or not chat_id:
        return {"ok": True}

    tg_token = os.environ["TELEGRAM_BOT_TOKEN"]
    if _frenar_si_abusa(tg_token, chat_id):
        return {"ok": True}

    if texto_usuario.startswith("/start"):
        codigo = texto_usuario.partition(" ")[2].strip()
        vincular_telegram(tg_token, chat_id, codigo)
        return {"ok": True}

    if texto_usuario.startswith("/olvidar"):
        sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
        ok = olvidar_memoria(sb, chat_id)
        requests.post(f"https://api.telegram.org/bot{tg_token}/sendMessage", timeout=15, json={
            "chat_id": chat_id,
            "text": "🧹 Listo: borré lo que recordaba de esta conversación." if ok else "No pude borrar la memoria ahora."})
        return {"ok": True}

    msg_id = enviar_progreso_tg(
        tg_token,
        chat_id,
        "⏳ Un momento, lo estoy revisando...",
    )

    background_tasks.add_task(
        procesar_consulta_telegram, tg_token, chat_id, texto_usuario, msg_id, None, _nombre_remitente(message.get("from"))
    )
    return {"ok": True}


# ─── MCP over SSE — endpoint nativo FastAPI ────────────────────────────────
# Implementación directa sin montar sub-app ASGI para máxima compatibilidad.
# Protocolo MCP/SSE: GET /sse abre el stream; POST /sse envía mensajes.

_MCP_TOKEN = os.getenv("MCP_AUTH_TOKEN", "").strip()  # sin valor por defecto: si no está definido, el MCP queda cerrado


def _verificar_token(request: Request) -> bool:
    """Comprueba Bearer token en header o ?token= en query string (comparación en tiempo constante)."""
    if not _MCP_TOKEN:
        return False
    auth = request.headers.get("authorization", "")
    dado = auth[7:].strip() if auth.lower().startswith("bearer ") else request.query_params.get("token", "")
    return hmac.compare_digest(dado.encode(), _MCP_TOKEN.encode())


def _mcp_tools_manifest() -> dict:
    """Devuelve el manifiesto JSON-RPC de herramientas MCP disponibles."""
    return {
        "tools": [
            {"name": "buscar_sismos_zona",
             "description": "Consulta USGS ComCat en tiempo real (M4.0+, 300 km, 96h) para una zona sísmica.",
             "inputSchema": {"type": "object", "properties": {"zona": {"type": "string"}, "horas": {"type": "integer", "default": 96}}, "required": ["zona"]}},
            {"name": "predecir_riesgo_sismico",
             "description": "Calcula probabilidad M6.5+ a 7d y 48h con modelo v8 regionalizado (4 regímenes tectónicos).",
             "inputSchema": {"type": "object", "properties": {"zona": {"type": "string"}}, "required": ["zona"]}},
            {"name": "comparar_baseline_zona",
             "description": "Compara predicción actual vs tasa histórica real de la zona en Supabase.",
             "inputSchema": {"type": "object", "properties": {"zona": {"type": "string"}}, "required": ["zona"]}},
            {"name": "consultar_sismos_usgs",
             "description": "Query libre USGS ComCat por lat/lon, radio, magnitud mínima y ventana temporal.",
             "inputSchema": {"type": "object", "properties": {
                 "lat": {"type": "number"}, "lon": {"type": "number"},
                 "radio_km": {"type": "number", "default": 300},
                 "magnitud_min": {"type": "number", "default": 4.0},
                 "horas": {"type": "integer", "default": 96}}, "required": ["lat", "lon"]}},
            {"name": "consultar_zonas_riesgo_supabase",
             "description": "Lee tabla zonas_riesgo_hoy de Supabase con el riesgo calculado hoy para las 20 zonas.",
             "inputSchema": {"type": "object", "properties": {}}},
            {"name": "consultar_sismos_historicos_supabase",
             "description": "Busca sismos históricos en la BD Supabase por zona y rango de fechas.",
             "inputSchema": {"type": "object", "properties": {"zona": {"type": "string"}, "dias": {"type": "integer", "default": 30}}, "required": ["zona"]}},
            {"name": "verificar_servicio_render",
             "description": "Health-check del backend Render con latencia.",
             "inputSchema": {"type": "object", "properties": {}}},
            {"name": "disparar_vigilar_render",
             "description": "Lanza el worker de vigilancia USGS en Render.",
             "inputSchema": {"type": "object", "properties": {}}},
            {"name": "verificar_frontend_vercel",
             "description": "Comprueba que el dashboard Vercel esté activo.",
             "inputSchema": {"type": "object", "properties": {}}},
        ]
    }


async def _ejecutar_herramienta(name: str, arguments: dict) -> dict:
    """Ejecuta la herramienta MCP solicitada delegando en mcp/server.py."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "mcp"))
        import server as mcp_server  # noqa: F401
        fn = getattr(mcp_server, name, None)
        if fn is None:
            return {"error": f"Herramienta '{name}' no encontrada"}
        import inspect
        result = fn(**arguments) if not inspect.iscoroutinefunction(fn) else await fn(**arguments)
        return result if isinstance(result, dict) else {"resultado": result}
    except Exception as exc:
        return {"error": str(exc)}


@app.get("/sse")
@app.get("/sse/")
async def mcp_sse_stream(request: Request):
    """Endpoint SSE del servidor MCP. Requiere Authorization: Bearer <token> o ?token=<token>."""
    if not _verificar_token(request):
        return Response(
            content='{"error": "Unauthorized: envíe Authorization: Bearer <token> (MCP_AUTH_TOKEN)"}',
            status_code=401,
            media_type="application/json",
        )

    async def event_stream():
        # Mensaje de bienvenida con lista de herramientas
        manifest = _mcp_tools_manifest()
        welcome = json.dumps({
            "jsonrpc": "2.0", "method": "notifications/initialized",
            "params": {"serverInfo": {"name": "Monitor Riesgo Sismico", "version": "8.0"},
                       "capabilities": {"tools": manifest}}
        }, ensure_ascii=False)
        yield f"event: message\ndata: {welcome}\n\n"

        # Mantener stream vivo con heartbeat cada 30s
        import asyncio
        while True:
            await asyncio.sleep(30)
            ts = datetime.now(timezone.utc).isoformat()
            yield f"event: ping\ndata: {json.dumps({'ts': ts})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.post("/sse")
@app.post("/sse/")
async def mcp_sse_message(request: Request):
    """Recibe mensajes JSON-RPC del cliente MCP y ejecuta la herramienta."""
    if not _verificar_token(request):
        return Response(
            content='{"error": "Unauthorized"}',
            status_code=401,
            media_type="application/json",
        )
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="JSON inválido")

    method = body.get("method", "")
    rpc_id = body.get("id", 1)

    if method == "initialize":
        return {
            "jsonrpc": "2.0", "id": rpc_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "Monitor Riesgo Sismico", "version": "8.0"},
                "capabilities": {"tools": _mcp_tools_manifest()},
            }
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rpc_id, "result": _mcp_tools_manifest()}

    if method == "tools/call":
        params = body.get("params", {})
        tool_name = params.get("name", "")
        arguments = params.get("arguments", {})
        result = await _ejecutar_herramienta(tool_name, arguments)
        return {
            "jsonrpc": "2.0", "id": rpc_id,
            "result": {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}]}
        }

    return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": f"Método '{method}' no soportado"}}


@app.get("/mcp-status")
async def mcp_status():
    """Diagnóstico público: confirma que el servidor MCP SSE está activo."""
    return {
        "mcp": "activo",
        "version": "8.0",
        "sse_url": "/sse",
        "auth": "Bearer token requerido (MCP_AUTH_TOKEN env var)",
        "herramientas": len(_mcp_tools_manifest()["tools"]),
    }
