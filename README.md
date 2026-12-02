# Último Módulo — Monitor de riesgo sísmico relativo

Sistema que lee cada hora los sismos reales del **USGS**, estima con un modelo de machine learning si el riesgo de un terremoto fuerte (M ≥ 6,5) **esta semana** está por encima de lo habitual en **20 regiones del mundo**, y lo explica en lenguaje simple por **web** y por **Telegram** (con alertas por usuario).

> **No predice terremotos.** No dice cuándo ni dónde ocurrirá uno: mide si el riesgo de hoy es mayor o menor que el normal de cada región, con probabilidades calibradas. Ante un sismo real, manda la protección civil de cada país.

Proyecto del Módulo 10 (Inesdi). Documentación para evaluadores abajo; el índice completo está en [`docs/README.md`](docs/README.md).

| | |
|---|---|
| Web | https://ultimo-modulo.vercel.app |
| API (docs interactivas) | https://ultimo-modulo.onrender.com/docs |
| Bot de Telegram | https://t.me/MonitorSismicoBot |

> La API usa el plan gratuito de Render: si lleva un rato sin uso, la primera petición tarda ~30 s en despertar.

## Qué hace

- **Mapa y tablero de 20 regiones** con «riesgo normal», «riesgo hoy» y «veces lo normal» (siempre las tres juntas para no dramatizar).
- **Cuentas de usuario y alertas**: cada usuario elige regiones y sensibilidad y recibe el aviso en su Telegram (con confirmación al crearlas).
- **Bot de Telegram** que responde en lenguaje cotidiano: cómo está un país o ciudad, último terremoto (con mapa), «¿hace cuánto no hay uno?», qué hacer antes/durante/después de un sismo, y análisis retrospectivo de las 96 h previas a un sismo pasado. Las respuestas frecuentes se arman por código; el LLM solo interviene en preguntas abiertas.
- **RAG** (pgvector) con una base de conocimiento propia, e historial de 90 763 sismos M4,5+ desde 2015, siempre citando la fuente.
- **Servidor MCP** para consultar zonas y predicciones desde un asistente de IA.

## Arquitectura

```mermaid
flowchart LR
    USGS[(USGS ComCat<br/>sismos reales)] --> API
    CRON[cron-job.org<br/>cada hora] -->|/vigilar| API
    subgraph Render
      API[FastAPI api/main.py<br/>modelo .joblib]
    end
    API <--> DB[(Supabase<br/>Postgres + Auth + RLS<br/>pgvector)]
    WEB[Web estática public/<br/>Vercel] <--> DB
    WEB -->|confirmar alerta| API
    API -->|alertas y respuestas| TG[Telegram Bot]
    TG -->|webhook| API
    API --> LLM[Gemini / OpenAI<br/>preguntas abiertas y RAG]
```

| Pieza | Tecnología | Dónde |
|---|---|---|
| Modelo | scikit-learn + SciPy (modelo multiplicativo sobre la tasa histórica de cada zona) | `api/*.joblib`, `api/train_*.py` |
| API y bot | FastAPI | Render (`render.yaml`) |
| Web | HTML + JS, Supabase JS | Vercel (`vercel.json`) |
| Datos y usuarios | Supabase (Postgres, Auth, RLS, pgvector) | `db/*.sql` |
| IA | Gemini (embeddings, búsqueda) y OpenAI (respuestas) | variables de entorno |
| Cron | cron-job.org llama a `/vigilar` | externo |

Detalle: [`docs/arquitectura.md`](docs/arquitectura.md).

## Estructura del repositorio

```
api/        FastAPI: main.py (API + webhook), bot_respuestas.py y bot_paises.py (bot), features_t3.py, train_*.py y modelos .joblib
public/     Web estática (index.html)
db/         SQL de Supabase (ejecutar en el orden de «Puesta en marcha»)
config/     zonas_t3_historicas.json (cajas de las 20 zonas) y paises.json (países, ciudades y umbral de «terremoto»)
rag/        Textos de la base de conocimiento (conocimiento/*.md)
scripts/    Descarga del catálogo USGS, reconstrucción del dataset, auditorías y exploraciones
mcp/        Servidor MCP        agente/  Worker que llama a /vigilar (hoy lo hace cron-job.org)
tests/      104 pruebas automáticas (sin red)
docs/       Documentación (brief, arquitectura, modelo, auditorías, despliegue)
```

Los archivos `CLAUDE.md`, `CLAUDE_HISTORY.md`, `AGENTS.MD` y `.claude/` son instrucciones y bitácora para el asistente de IA (Claude Code) con el que se desarrolló el proyecto; no hacen falta para ejecutarlo.

## El modelo en una página

Para cada zona y día: *¿hay M ≥ 6,5 en los 7 días siguientes?* El modelo parte de la **tasa histórica de la zona** y la multiplica por un factor según los sismos de las últimas 96 h (cercanos ≤ 200 km, regionales ≤ 500 km y de profundidad intermedia). Se evaluó con partición temporal estricta (entrena hasta 2023, prueba 2024–2026, con 7 días de separación):

| Prueba 2024–2026 (19 860 filas, 299 positivos) | ROC-AUC | PR-AUC | Brier |
|---|---|---|---|
| Línea base: tasa histórica por zona | 0,632 | 0,028 | 0,01484 |
| v7 multiplicativo | 0,655 | 0,035 | 0,01480 |
| **v8 regional (el que carga la API; v7 de respaldo)** | 0,647 | 0,031 | 0,01481 |

**Veredicto honesto:** mejora modesta sobre la línea base y probabilidades bien calibradas; predecir terremotos sigue siendo un problema abierto. Ideas probadas que *no* mejoraron el modelo (fase lunar, silencio sísmico, sismos pequeños, placas vecinas…) están en [`docs/exploracion_patrones_2026-11-30.md`](docs/exploracion_patrones_2026-11-30.md). Explicación completa: [`docs/modelo_ml.md`](docs/modelo_ml.md).

## Probar sin claves (2 minutos)

Requiere Python 3.11+.

```bash
python -m venv .venv && source .venv/bin/activate      # en Windows: .venv\Scripts\activate
pip install -r api/requirements.txt
uvicorn api.main:app --port 8000
```

Abre http://localhost:8000/docs. Sin ninguna clave funcionan `GET /health` (versión y métricas del modelo) y `POST /predict`, por ejemplo:

```bash
curl -X POST localhost:8000/predict -H "Content-Type: application/json" \
  -d '{"zona":"Taiwan","loc200_n96_con":0,"loc200_n96_sin45":0,"loc500_n96_con":0,"lat_n96_prof70_150":0}'
```

Pruebas automáticas (sin red ni claves):

```bash
python -m unittest discover tests
```

## Puesta en marcha completa (réplica propia)

Necesitas cuentas gratuitas en Supabase, Render, Vercel y un bot de Telegram. Las variables están documentadas en [`.env.example`](.env.example).

1. **Supabase**: crea un proyecto y, en *SQL Editor*, ejecuta en este orden: `db/00_tablas_base.sql` → `db/seguridad_y_telegram.sql` → `db/zonas_riesgo_hoy.sql` → `db/rag_pgvector.sql` → `db/sismos_historicos.sql` → `db/memoria_chat.sql` → `db/pais_chat.sql` → `db/cuota_chat.sql` → `db/seguridad_vinculos.sql`. El primero crea las 20 zonas y las alertas; los demás añaden RLS, RAG, historial y memoria del bot.
2. **Telegram**: crea un bot con `@BotFather` y guarda el token.
3. **API en Render**: *New → Blueprint* sobre este repositorio (`render.yaml`). Carga las variables de `.env.example` (mínimo `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `GEMINI_API_KEY`).
4. **Webhook del bot** (una vez), con un secreto que Telegram reenvía en cada llamada. Define `TELEGRAM_WEBHOOK_SECRET` en Render (letras, números, `_` y `-`) y registra: `https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://<tu-servicio>.onrender.com/telegram-webhook&secret_token=<TELEGRAM_WEBHOOK_SECRET>`
5. **Web en Vercel**: en `public/index.html` cambia `SUPABASE_URL`, `SUPABASE_ANON_KEY` y `API` (líneas ~686–689) por los de tu proyecto y ejecuta `npx vercel --prod`. La clave `anon` es pública por diseño; la `service_role` nunca va en la web.
6. **Vigilancia horaria**: define `CRON_SECRET` en Render y un cron externo (p. ej. cron-job.org) que llame a `GET https://<tu-servicio>.onrender.com/vigilar?key=<CRON_SECRET>`. Sin `CRON_SECRET` los endpoints de mantenimiento quedan abiertos.
7. **Conocimiento y historial (opcional)**: `GET /rag/ingestar` indexa `rag/conocimiento/*.md`; `GET /historial/cargar?desde=2015-01-01&hasta=2026-12-01` carga el historial M4,5+ (por tramos de pocos años).

Despliegue en detalle: [`docs/deploy/render.md`](docs/deploy/render.md) y [`docs/deploy/vercel.md`](docs/deploy/vercel.md).

## Seguridad

Secretos solo en variables de entorno (nunca en el repositorio), RLS en todas las tablas de Supabase, firma del webhook de Telegram, clave en los endpoints de mantenimiento, token en el MCP y límite de mensajes por chat. Modelo de amenazas, estado y pasos de endurecimiento: [`docs/seguridad.md`](docs/seguridad.md).

**Privacidad:** aviso de privacidad y términos públicos en la web (`public/privacidad.html`, `public/terminos.html`), consentimiento al registrarse, retención de conversaciones de 7 días y borrado de datos desde el bot (`/borrarmisdatos`) y desde la web («Eliminar mi cuenta»). Detalle interno: [`docs/privacidad.md`](docs/privacidad.md).

## Reproducir los datos y el modelo

Los CSV no están en el repositorio (pesan decenas de MB), pero **se regeneran de cero con USGS** (sin claves): descarga del catálogo → reconstrucción del dataset por zona y día → entrenamiento. El dataset reconstruido reproduce al 99,9 % el original. Pasos y comprobaciones en [`docs/reproducir_datos_y_modelo.md`](docs/reproducir_datos_y_modelo.md).

## Límites conocidos

- Mide riesgo **relativo** a 7 días por región; no es un pronóstico ni una alerta temprana (USGS publica cada sismo con minutos de retraso).
- Las cajas de las 20 zonas no tienen validación sismológica experta ([`docs/definicion_geografica_zonas.md`](docs/definicion_geografica_zonas.md)); el M7,4 de Attu (Aleutianas) cae justo fuera de su caja.
- Los países sin zona del modelo (p. ej. Italia, España) solo reciben datos de sismos pasados y consejos de seguridad, no un número de riesgo.
- Datos: USGS ComCat (dominio público). Uso académico.
