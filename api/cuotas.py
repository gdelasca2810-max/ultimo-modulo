"""Cupo de preguntas con IA por chat de Telegram.

Cada chat tiene 10 preguntas con IA en total (no se renuevan). Solo cuentan las que cuestan dinero (preguntas abiertas,
sismos pasados y búsquedas de víctimas/daños); todo lo armado por código (riesgo de un país, último terremoto, qué hacer,
menú) es gratis e ilimitado. Al agotarse, el usuario pide 10 más y el admin (chat TELEGRAM_CHAT_ID) las aprueba o rechaza
con botones en su Telegram. El admin no tiene límite.

Estado en la tabla `cuota_chat` (db/cuota_chat.sql). Si la tabla no existe o falla, se usa un respaldo en memoria
(se pierde al reiniciar el servicio): el límite sigue funcionando, solo es menos duradero.
"""
import html
import os
from datetime import datetime, timedelta, timezone

INICIAL = int(os.getenv("CUOTA_INICIAL", "10"))
BLOQUE = int(os.getenv("CUOTA_BLOQUE", "10"))
AVISAR_CUANDO_QUEDEN = 3
LIMITE_DIARIO = int(os.getenv("IA_LIMITE_DIARIO", "200"))  # tope global de preguntas con IA por día (0 = sin tope)
_TOPE_AVISADO: dict = {"dia": None}
RETENCION_DIAS = 365  # el contador de un chat inactivo se borra pasado este tiempo
_MEM: dict = {}  # respaldo si la tabla no está disponible


def es_admin(chat_id: str) -> bool:
    admin = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    return bool(admin) and str(chat_id) == admin


def _nueva(chat_id: str) -> dict:
    return {"chat_id": str(chat_id), "usadas": 0, "concedidas": INICIAL, "solicitud_pendiente": False}


def _leer(sb, chat_id: str) -> dict:
    chat_id = str(chat_id)
    try:
        filas = sb.table("cuota_chat").select("*").eq("chat_id", chat_id).limit(1).execute().data
        if not isinstance(filas, list):
            raise TypeError("respuesta inesperada de cuota_chat")
        if filas:
            return filas[0]
        fila = _nueva(chat_id)
        sb.table("cuota_chat").insert(fila).execute()
        return fila
    except Exception as e:
        print(f"[cuota] tabla no disponible ({type(e).__name__}): uso respaldo en memoria", flush=True)
        return _MEM.setdefault(chat_id, _nueva(chat_id))


def _guardar(sb, fila: dict, cambios: dict) -> None:
    fila.update(cambios)
    if fila["chat_id"] in _MEM and _MEM[fila["chat_id"]] is fila:
        return  # ya está en el respaldo en memoria
    try:
        sb.table("cuota_chat").update({**cambios, "actualizado": datetime.now(timezone.utc).isoformat()}) \
            .eq("chat_id", fila["chat_id"]).execute()
    except Exception as e:
        print(f"[cuota] no pude guardar ({type(e).__name__}): respaldo en memoria", flush=True)
        _MEM[fila["chat_id"]] = fila


def _fila_global(sb) -> dict:
    """Contador del día (UTC) de TODAS las preguntas con IA. Vive en cuota_chat con un identificador que no es un chat."""
    return _leer(sb, "global:" + datetime.now(timezone.utc).date().isoformat())


def ia_disponible(sb) -> bool:
    """False si ya se alcanzó el tope diario global: protege el gasto aunque alguien cree muchas cuentas de Telegram."""
    if LIMITE_DIARIO <= 0:
        return True
    return int(_fila_global(sb)["usadas"]) < LIMITE_DIARIO


def tope_recien_alcanzado(sb) -> bool:
    """True una sola vez por día, justo al alcanzar el tope (para avisar al admin)."""
    if LIMITE_DIARIO <= 0:
        return False
    hoy = datetime.now(timezone.utc).date().isoformat()
    if _TOPE_AVISADO["dia"] != hoy and int(_fila_global(sb)["usadas"]) >= LIMITE_DIARIO:
        _TOPE_AVISADO["dia"] = hoy
        return True
    return False


def consumir(sb, chat_id: str, nombre: str = "") -> bool:
    """True si el chat puede hacer una pregunta con IA (y la descuenta)."""
    if es_admin(chat_id):
        return True
    fila = _leer(sb, chat_id)
    if int(fila["usadas"]) >= int(fila["concedidas"]):
        return False
    _guardar(sb, fila, {"usadas": int(fila["usadas"]) + 1})  # el nombre NO se guarda aquí: solo al pedir más (minimización)
    if LIMITE_DIARIO > 0:
        g = _fila_global(sb)
        _guardar(sb, g, {"usadas": int(g["usadas"]) + 1})
    _purgar_inactivos(sb)
    return True


def _purgar_inactivos(sb) -> None:
    """Retención acotada: se borran los contadores de chats sin actividad en RETENCION_DIAS (12 meses)."""
    try:
        limite = (datetime.now(timezone.utc) - timedelta(days=RETENCION_DIAS)).isoformat()
        sb.table("cuota_chat").delete().lt("actualizado", limite).execute()
    except Exception:
        pass  # sin tabla (respaldo en memoria) no hay nada que purgar


def devolver(sb, chat_id: str) -> None:
    """Reembolsa una pregunta cuando la IA falló y el usuario no recibió respuesta."""
    if es_admin(chat_id):
        return
    fila = _leer(sb, chat_id)
    if int(fila["usadas"]) > 0:
        _guardar(sb, fila, {"usadas": int(fila["usadas"]) - 1})
        if LIMITE_DIARIO > 0:
            g = _fila_global(sb)
            if int(g["usadas"]) > 0:
                _guardar(sb, g, {"usadas": int(g["usadas"]) - 1})


def restantes(sb, chat_id: str):
    """Preguntas con IA que le quedan (None = ilimitadas)."""
    if es_admin(chat_id):
        return None
    fila = _leer(sb, chat_id)
    return max(0, int(fila["concedidas"]) - int(fila["usadas"]))


def pedir_mas(sb, chat_id: str, nombre: str = "") -> dict:
    """Marca la solicitud. Devuelve la fila y `ya_pendiente` (True si ya había una sin resolver)."""
    fila = _leer(sb, chat_id)
    if fila.get("solicitud_pendiente"):
        return {**fila, "ya_pendiente": True}
    cambios = {"solicitud_pendiente": True, "solicitado_en": datetime.now(timezone.utc).isoformat()}
    if nombre:
        cambios["nombre"] = nombre
    _guardar(sb, fila, cambios)
    return {**fila, "ya_pendiente": False}


def resolver(sb, chat_id: str, aprobar: bool):
    """Aprueba (+BLOQUE) o rechaza la solicitud. None si no había ninguna pendiente (p. ej. botón repetido)."""
    fila = _leer(sb, chat_id)
    if not fila.get("solicitud_pendiente"):
        return None
    previa = dict(fila)
    cambios = {"solicitud_pendiente": False, "nombre": None}  # el nombre ya no hace falta: se borra al resolver
    if aprobar:
        cambios["concedidas"] = int(fila["concedidas"]) + BLOQUE
    _guardar(sb, fila, cambios)
    return previa


# ── Mensajes ────────────────────────────────────────────────────────────────────────────────────

def mensaje_sin_cupo(sb, chat_id: str):
    fila = _leer(sb, chat_id)
    if fila.get("solicitud_pendiente"):
        return ("⏳ Ya usaste tus preguntas con IA y tu solicitud de más está pendiente: te aviso apenas la revisen.\n"
                "Mientras tanto, lo demás sigue funcionando: escribe un país o ciudad, «último terremoto en…» o /seguridad."), None
    return (f"🔒 Ya usaste tus {fila['concedidas']} preguntas con IA.\n"
            "Lo demás sigue siendo gratis y sin límite: cómo está un país o ciudad, el último terremoto, qué hacer ante un sismo.\n"
            f"¿Quieres {BLOQUE} preguntas más? Se lo pido al administrador."), \
        [[{"text": f"Pedir {BLOQUE} más", "callback_data": "cuota:pedir"}]]


def mensaje_pausa_global():
    return ("⏸️ La IA está en pausa por hoy: el servicio gratuito llegó a su límite diario de preguntas.\n"
            "No gastaste ninguna de las tuyas. Lo demás sigue funcionando (países, ciudades, últimos terremotos, qué hacer) "
            "y mañana vuelve la IA."), None


def mensaje_estado(sb, chat_id: str):
    n = restantes(sb, chat_id)
    if n is None:
        return "♾️ Eres administrador: preguntas con IA ilimitadas.", None
    fila = _leer(sb, chat_id)
    texto = f"💬 Te quedan <b>{n}</b> de {fila['concedidas']} preguntas con IA. Lo demás (países, ciudades, últimos terremotos, qué hacer) es gratis e ilimitado."
    return texto, ([[{"text": f"Pedir {BLOQUE} más", "callback_data": "cuota:pedir"}]] if n <= AVISAR_CUANDO_QUEDEN else None)


def nota_restantes(sb, chat_id: str) -> str:
    """Pie para las respuestas con IA cuando quedan pocas."""
    n = restantes(sb, chat_id)
    if n is None or n > AVISAR_CUANDO_QUEDEN:
        return ""
    return f"\n\n💬 Te quedan {n} pregunta(s) con IA." if n else "\n\n🔒 Esta fue tu última pregunta con IA."


def solicitud_para_admin(fila: dict):
    quien = html.escape(fila.get("nombre") or "un usuario")  # el nombre lo pone el usuario: sin HTML en el aviso al admin
    texto = (f"📩 <b>Solicitud de {BLOQUE} preguntas más</b>\n"
             f"Usuario: {quien}\nChat: <code>{fila['chat_id']}</code>\n"
             f"Usó {fila['usadas']} de {fila['concedidas']} preguntas con IA.")
    botones = [[{"text": f"✅ Aprobar +{BLOQUE}", "callback_data": f"adm:ok:{fila['chat_id']}"},
                {"text": "❌ Rechazar", "callback_data": f"adm:no:{fila['chat_id']}"}]]
    return texto, botones
