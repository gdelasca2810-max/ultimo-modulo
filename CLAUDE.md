# CLAUDE.md

Guía para Claude Code en este proyecto. Aquí solo van **reglas y hechos vigentes**, cortos. El detalle vive en `docs/` y la crónica en `CLAUDE_HISTORY.md`.

## Descripción
- Repo: https://github.com/gdelasca2810-max/ultimo-modulo (público, rama `main`; por eso ningún secreto va en el código ni en el historial).
- Deploy frontend: Vercel (`vercel.json`, publica `public/`). Detalle en `docs/deploy/vercel.md`.
- Deploy backend: Render vía Blueprint `render.yaml` (estático, `public/`, autodeploy). URL: https://ultimo-modulo.onrender.com. Detalle en `docs/deploy/render.md`.
- Backend real: `api/main.py` (FastAPI + `modelo_sismos_v8.joblib`, fallback v7), `/vigilar?key=CRON_SECRET` → Supabase + Telegram. Frontend en Vercel: https://ultimo-modulo.vercel.app.
- Métricas en 96 h: `loc200` (mide ≤300 km por compatibilidad, somero 5–40 km), `loc500` (≤500 km) y `prof70_150` (70–150 km en cajas laterales). Modelo v7 multiplicativo activo.
- Web (`public/index.html`): con sesión, usuario+Telegram en la barra superior y franja de 4 indicadores en carrusel; «Mis alertas», «Todas las regiones» y «Cómo leer estos datos» en un acordeón (una sección abierta a la vez; botones de cabecera «Activar mis alertas» / «Ver todas las regiones» las abren con `abrirSeccion`). Sin sesión: tarjeta de acceso y las 4 tarjetas bajo el mapa. Botón del bot con robot y onda.
- Web: pestaña «Tablero» junto al mapa real (`public/index.html`): regiones como territorios con ficha «veces lo normal», zoom por continente (Mundo/América/Asia/Oceanía), panel de detalle; usa los mismos datos de `zonas_sismicas`. Posiciones y conexiones ilustrativas (`TAB_TERR`).
- Bot de Telegram (`api/bot_respuestas.py`): ranking «ahora» por multiplicador (no por probabilidad absoluta), ficha de zona de 3 líneas, botones en línea y comandos `/riesgo /zona /zonas /ayuda`; respuestas frecuentes sin LLM. Memoria por chat (`memoria_chat`, SQL en `db/memoria_chat.sql`, `/olvidar` la borra) y análisis retrospectivo de las 96 h previas a un sismo pasado (USGS, ~30 s).
- Bot por país (`api/bot_paises.py`, `config/paises.json`): «último(s) terremoto(s) en X», «hace cuánto no hay uno», `/seguridad` (antes/durante/después) y `/pais` («mi país» en `pais_chat`, SQL `db/pais_chat.sql`); USGS en vivo, sin LLM; «terremoto» = umbral por país (editable en el JSON), «sismo» = M4,5+.
- Cupo del bot (`api/cuotas.py`, SQL `db/cuota_chat.sql`): 10 preguntas con IA por chat, no se renuevan; solo cuentan las que usan IA (abiertas, sismos pasados, víctimas/daños). Al agotarlas el usuario pide 10 más y el admin (`TELEGRAM_CHAT_ID`) las aprueba con botones; el admin es ilimitado. Sin la tabla usa respaldo en memoria.
- Privacidad: avisos públicos `public/privacidad.html` y `public/terminos.html` (responsable: Giancarlo De Las Casas, España; proyecto académico), consentimiento al registrarse (`acepta_aviso`), conversaciones 7 días (`MEMORIA_DIAS`), `/privacidad`, `/borrarmisdatos` y `POST /cuenta/eliminar`. Detalle en `docs/privacidad.md`.
- IA del bot: pie «generada con IA» solo en respuestas redactadas por un modelo (`PIE_IA`), tope de tokens de salida `IA_MAX_TOKENS`, anti-inyección en `api/saneo.py`. Las preguntas sobre directrices/prompt (`/reglas`, «¿qué directrices tienes?») se declinan por código, sin describir las reglas ni enlazar al repositorio. Seguridad y cupos en `docs/seguridad.md`.
- Presentación: `public/presentacion.html` (cronómetro por paso persistente, enlazada desde el pie de la web).
- Simulacro de vigilancia: `POST /admin/simulacro` con botón «Enviar mensaje» en la barra superior de `public/index.html` (sin teclear claves: sesión de Supabase del administrador = quien tiene vinculado TELEGRAM_CHAT_ID; vista previa a ti y confirmación; mensaje de vigilancia marcado «SIMULACRO» a todos los de `vinculos_telegram`).
- `/predict` valida la entrada (`ConsultaRiesgo`): enteros 0–2000, `sin45 ≤ con ≤ loc500`, zona 1–80 caracteres; 422 con mensajes en español claro (manejador `RequestValidationError`). La zona se acepta sin importar mayúsculas/tildes/espacios (`resolver_zona`, devuelve el nombre oficial); «Japon» no se resuelve (sin alias geográficos): el 404 sugiere parecidas y lista las 20; `GET /zonas` devuelve los nombres exactos.
- No commitear `.github/workflows/vigilancia_sismica.yml` (GitHub rechaza el push).

## Mapa de documentos (leer bajo demanda con `@`)
| Tema | Archivo |
|---|---|
| Portada para evaluadores: qué es, arquitectura, cómo replicarlo | `README.md` (índice de docs: `docs/README.md`) |
| Regenerar datos y reentrenar el modelo | `docs/reproducir_datos_y_modelo.md` |
| Reglas de memoria y documentación | `docs/claude/memoria.md` |
| Uso de modelos y agentes | `docs/claude/modelos.md` |
| Brief (problema, usuarios, alcance) | `docs/brief.md` |
| Arquitectura, usuarios, RAG | `docs/arquitectura.md` |
| Modelo de machine learning | `docs/modelo_ml.md` |
| Exploración de indicadores (lunar, placas, silencio, sismos pequeños…): ninguno mejora al modelo | `docs/exploracion_patrones_2026-11-30.md` |
| Pendientes | `docs/todo.md` |
| Despliegue en Vercel | `docs/deploy/vercel.md` |
| Despliegue en Render | `docs/deploy/render.md` |
| Historia de sesiones | `CLAUDE_HISTORY.md` |

## Memoria y documentación (resumen; detalle en `docs/claude/memoria.md`)
- **Al terminar cada tarea (una sola vez, sin que lo pidan)** actualizar las capas que toque, sin duplicar texto:
  1. `CLAUDE.md`: solo el hecho técnico vigente (una línea).
  2. El doc de su tema en `docs/`.
  3. `CLAUDE_HISTORY.md`: qué se hizo en la sesión (fecha, 2-4 líneas).
  4. Memoria: `project_<tema>_<fecha>.md` + una línea en `MEMORY.md`.
- Memoria = un archivo por hecho, con frontmatter (`name`, `description`, `metadata.type`: user | feedback | project | reference). `MEMORY.md` es solo el índice: una línea por archivo, sin contenido.
- Antes de crear un recuerdo, buscar uno existente y actualizarlo. Borrar los que resulten falsos.
- Fechas siempre absolutas (`AAAA-MM-DD`), nunca «ayer» o «el jueves».
- «continúa» / «sigue»: reanudar SOLO la tarea interrumpida; primero listar qué falta y qué ya está hecho.
- Si `MEMORY.md` pasa de ~17 KB, compactarlo: mover detalle a los archivos de tema y unir entradas viejas.

## Modelos (resumen; detalle en `docs/claude/modelos.md`)
- La sesión corre en **Sonnet** (`.claude/settings.json`).
- **Opus** solo para lo de alto impacto: arquitectura, seguridad, pagos, features grandes, deuda crítica → primero un plan con el agente `Plan` y `model: "opus"`; luego se ejecuta con Sonnet.
- **Haiku** para lo mecánico de solo lectura (buscar, contar, listar, leer registros) → agente `haiku-lectura`.
- Sub-tareas cortas: hacerlas directo, sin agente. Nunca un fork para cambiar de modelo (el fork usa el modelo de la sesión).
