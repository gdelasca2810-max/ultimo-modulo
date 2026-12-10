# Historia de sesiones

Una entrada por sesión, la más reciente arriba. Formato:

## AAAA-MM-DD — tema
- Qué se hizo (2-4 líneas).
- Qué quedó pendiente.

## 2026-12-03 — Bot: bucle infinito al elegir país desde el menú
- Pulsar «Elegir mi país» y luego un país repetía la pregunta del país sin parar: el disparador `paismenu` se guardaba en memoria con el mismo `tipo` ("pais_pregunta") que una pregunta real pendiente, así que al elegir el país el código repetía el texto `"paismenu"` literal, reentrando al mismo menú. Corregido con un tipo propio (`pais_menu`) que no se repite como pregunta pendiente; test de regresión en `tests/test_bot_paises.py`. 179/179 tests OK. Commit `8fda6cd`, pusheado.

## 2026-12-03 — Bot: ya no revela sus directrices ni enlaza al código
- A pedido del autor, el bot de Telegram ya no explica sus reglas internas ni enlaza al repositorio cuando se le pregunta por sus directrices/prompt (`/reglas`, «¿qué directrices tienes?»): ahora declina, sigue sin usar IA ni gastar cupo. Revertida la decisión anterior («responder por código porque el repo es público»). Tests de `test_transparencia_ia.py` actualizados; 178/178 OK.
- Antes de este cambio: verificación de seguridad del working tree (sin el historial completo de git) a pedido del usuario — `data/zona_dia_11a.csv` no está trackeado y no se hallaron claves hardcodeadas en los archivos de texto del repo; registrado en `docs/todo.md`.

## 2026-11-30 — Cron, /health y workflow
- Arreglado `/health` (500 con el modelo v8, commit a263906). Workflow de GitHub desactivado (cuenta bloqueada por facturación); revisar el 2026-12-01. Recomendado un job que mantenga Render despierto (`/health` cada 10 min en horario de cron).

## 2026-12-01 — Web: panel plegable, carrusel y botón del bot
- Rediseño elegido por el usuario (opción B de 2 mockups): usuario y Telegram en la barra superior, franja de 4 indicadores con autoavance (con sesión), acordeón con «Mis alertas», «Todas las regiones vigiladas» y «Cómo leer estos datos» (guía como lista de conceptos + detalle), botón «Ver todas las regiones» que abre y desplaza como «Activar mis alertas», y botón del bot rosa/violeta con robot y onda. Paleta de estado validada con `validate_palette.js` (verde de la barra oscurecido a `#14975f`). Probado en navegador (sin sesión, sesión simulada y 390 px). Pendiente: `npx vercel --prod`.

## 2026-12-01 — Web: pestaña «Tablero»
- Mockup interactivo (artefacto) aprobado por el usuario y llevado a `public/index.html`: vista alternativa al mapa con territorios coloreados por estado (misma lógica `nivelRiesgo`), ficha «veces lo normal», zoom por continente, «solo elevadas», panel de detalle con accesos al mapa real, la tabla y la creación de alertas. Probado en navegador con datos reales y en 390 px. Pendiente: `npx vercel --prod` por el usuario.
- Formulario de acceso: ahora es un `<form>`; Enter en el correo o la contraseña inicia sesión (antes solo el botón «Entrar»).

## 2026-11-30 — Exploración de indicadores
- Probadas 9 ideas con controles (Kamchatka caso a caso, fases lunares y antípoda, tasa 4d/30d, silencio, placas vecinas PB2002, astronomía, sismos pequeños hasta M1,0 en 3 zonas, modelo combinado y mezcla por zona). Ninguna mejora al modelo; la única pista (silencio en Tonga y Chile/Perú) no se replicó con datos 1990–2014. Documentado en `docs/exploracion_patrones_2026-11-30.md`; scripts en `scripts/exploracion/`.

## 2026-11-30 — Bot más fluido
- Causa de las respuestas largas/erróneas: ordenaba por probabilidad absoluta y usaba la misma plantilla de 6 bloques para todo. Ahora: ranking por multiplicador con nota de la zona más probable «por naturaleza», ficha corta por zona, botones (Detalle / Top de hoy), comandos y aviso de la antigüedad de los datos; el LLM solo para lo abierto (prompt breve) o el detalle. Tests en `tests/test_bot_respuestas.py`.
- Arreglo de USGS (endtime exclusivo, ±1 día por hora local, magnitud aproximada) tras la evidencia de Telegram.

## 2026-11-30 — Bot: sismos recientes, análisis retrospectivo y memoria
- El bot no reconocía «ayer/anoche/hubo»: ampliado el filtro y las fechas recientes van directo a USGS.
- Nuevo análisis retrospectivo: dado un sismo pasado, reconstruye las 96 h previas (USGS, mismas features que producción) en la zona cuya caja de destino lo contiene y dice si la regla de alerta se habría activado.
- Memoria por chat (`memoria_chat`, 8 turnos, 30 días, `/olvidar`). Tests en `tests/test_bot_retro.py`.

## 2026-11-26 — Modelo v8 regionalizado y herramientas MCP
- Modelo v8 regionalizado (`api/train_t3_regional.py` y `api/modelo_sismos_v8.joblib`): reglas diferenciadas por régimen (R1 Arcos someros, R2 Subducción fosa, R3 Losa profunda, R4 Fallas baja tasa).
- API (`api/main.py`) actualizada para soportar v8, calculando predicciones y devolviendo régimen y explicación física.
- Frontend (`public/index.html`) actualizado para mostrar el badge de régimen por región.
- MCP Server (`mcp/server.py` y `.vscode/mcp.json`): añadidas herramientas de conexión y consulta para Supabase, Render y Vercel.
- Pendiente: commit y despliegue a Render y Vercel.

## 2026-11-26 — Radio local de 300 km (modelo v7) y despliegues
- Exploración de bandas de profundidad y radios; aplicado 300 km con 5–40 km. Modelo v7 (AUC y AP mejoran con IC95 sin cero en test 2024+). Columnas `loc200_*` conservadas (miden ≤ 300 km). Ver `docs/PLAN_PRODUCCION_MODELO.md`.
- Render desplegó el commit 8ea1bf2 sirviendo v7; `/vigilar` verificado en vivo (31 s en frío, 8 s con caché). Supabase actualizado con conteos a 300 km.
- Frontend desplegado a producción en Vercel (`npx vercel --prod`).
- Pendiente: prueba de alerta real de Telegram sujeta a un enjambre real o mediante modo de simulación (`CRON_SECRET`).

## 2026-11-25 — Todo M4,0 (modelo v6)
- Decisión del usuario: sin umbral M4,5. Features, dataset, entrenamiento, `/vigilar`, web y pruebas pasan a M4,0; modelo v6; historia GK de 2 600 días con caché. Detalle en `docs/PLAN_PRODUCCION_MODELO.md`.

## 2026-11-25 — Modelo v5 y /vigilar alineado con el entrenamiento
- `api/features_t3.py` (única definición de features), `/vigilar` M4,0+ con Gardner–Knopoff, modelo multiplicativo v5 (supera al baseline en test 2024+), textos de web y Telegram actualizados, 31 pruebas. Sin commit/push.
- Pendiente (usuario): revisar `git diff`, commit sin el workflow, desplegar API y web.

## 2026-11-25 — Producción segura del modelo (baseline opcional)
- Modo `MODO_PREDICCION=baseline_zona` (apagado por defecto) con `api/baseline_tasa_zona.json`; `api/criterios_despliegue.py`; 25 pruebas en `tests/`. Modelo activo intacto. Ver `docs/PLAN_PRODUCCION_MODELO.md`.
- Pendiente (usuario): decidir alertas/web con baseline y validar las cajas.

## 2026-11-25 — Auditoría de reproducibilidad del modelo
- Solo lectura: `docs/auditoria_datos_modelo.md`, `docs/diccionario_dataset_modelo.md`, `docs/zonas_modelo.csv`, `scripts/verificar_reproducibilidad_modelo.py` y `scripts/descargar_catalogo_usgs.py` (sin ejecutar). Sin commit.
- Hallazgos: fuga en `media_96h_zona`/`p90_con_11a`, generador y catálogo crudo ausentes, Sumatra/Andaman fuera del modelo, 202 episodios efectivos.

## 2026-11-25 — Etiquetas de actividad coherentes y fallo del cron
- Web y Telegram usan la misma lógica de estado. Columnas renombradas: Radio ≤ 200 km, Radio ≤ 500 km (nueva) y Profundidad intermedia (70–150 km, dentro de 500 km). Cada fila y mensaje explica qué impulsa el número. Commit 20b7443.
- Cron de las 16 h falló («response larger than the allowed limit»): hipótesis, arranque en frío de Render. `/vigilar` solo pesa ~194 B.
- Aclarado el rango 200–500 km: si hay 0 sismos a ≤200 km pero sí a ≤500 km, web y Telegram dicen que están entre 200 y 500 km (regionales, no inmediatos).
- Pendiente: job de calentamiento a las 15:50 en cron-job.org, definir `CRON_SECRET` en Render, confirmar Render Live.

## 2026-11-24 — Web en lenguaje simple y docs del modelo
- Web reescrita (riesgo hoy, top 3, pasos, tabla móvil), `db/zonas_riesgo_hoy.sql`, `/vigilar` guarda `actualizado_en`. Nuevo `docs/modelo_ml.md`; `docs/todo.md` completado.

## 2026-11-24 — Bot: OpenAI + Gemini, RAG verificado
- Timeouts de Gemini tolerados; bot con OpenAI `gpt-6-luna` primero y Gemini de respaldo (`GEMINI_MODELS`). RAG indexado con embeddings de Gemini (16 fragmentos) y probado en Telegram. OpenAI sin crédito para embeddings.

## 2026-11-24 — RAG y deck
- RAG con pgvector: `rag/conocimiento/`, `db/rag_pgvector.sql`, `/rag/ingestar`, recuperación en el bot. Deck rellenado (nombre, fecha, métricas ROC-AUC 0,64 / PR-AUC 0,046 / Brier 0,014, ejemplo Antillas/Caribe 6,8x). `.vercelignore` añadido.

## 2026-11-24 — Telegram por usuario y RLS
- Tabla `vinculos_telegram`, `/start <código>` en el bot, `/bot-info`, botón en la web; `/vigilar` envía a cada dueño. RLS ejecutado en Supabase. Desplegado (Render + `npx vercel --prod`) y verificado: `chats_notificados: 1`.

## 2026-11-24 — Mensaje Telegram, estructura y docs
- `api/main.py`: `construir_mensaje_alerta` (lenguaje simple, plurales), caso sin sismos <500 km = AVISO POR MODELO, `<` escapado. CSV movido a `data/`. Nuevos `docs/arquitectura.md` (usuarios/RLS/RAG) y `docs/todo.md`. Pendientes ahora en `docs/todo.md`.

## 2026-11-24 — Alertas Telegram y umbral 0.5x
- Frontend: umbral editable (`id="umbral"`, min 0.1, `datalist` con 0.5x para pruebas); 20 alertas de prueba a 0.5x en `alertas_usuario`.
- Backend `api/main.py`: `formatear_frecuencia_habitual`, `describir_nivel_usuario` (estados coherentes + `resumen_simple`), envío a Telegram por lotes (4, máx. 4000 chars) con respaldo en texto plano ante 400. `/vigilar` desplegado en Render sin 500/400.
- Pendiente: caso `loc200_con==0` y `loc500_con==0` con multiplicador >=1.5 (p. ej. Filipinas Luzon) no debe salir MODERADO; plural «1 sismo cercano»; subir alertas web de 0.5x a 1.5x/2.0x tras las pruebas.

## 2026-11-24 — Presentación
- Fases técnicas dadas por terminadas (ML calibrado, API FastAPI en Render, Supabase, web en Vercel, MCP). Se creó el deck de 12 diapositivas (Artifact https://claude.ai/artifact/AEEfteDMUSCFABaJu7QxRB) con notas del orador.
- Pendiente: completar `[Tu nombre]`, `[Fecha]`, métricas (ROC-AUC/PR-AUC/Brier desde `/health`) y zona de ejemplo; revisar el deck; ensayar la demo; decidir qué commitear (workflow, `.gitignore`, `.vscode/`, `AGENTS.MD`).

## 2026-11-23 — Subida a GitHub
- Se inicializó git y se creó el repo privado gdelasca2810-max/ultimo-modulo; commit inicial con la estructura (CLAUDE.md, docs/, .claude/).
- Pendiente: nada.
- Corrección: el repo se movió a la cuenta gdelasca2810-max (el usuario no quería Nutriberry; borra él el repo viejo).

## 2026-11-23 — Render
- Se añadió `render.yaml` (sitio estático de arranque en `public/`) y `docs/deploy/render.md`.
- Blueprint conectado por el usuario el 2026-11-23. Live en https://ultimo-modulo.onrender.com (HTTP 200 verificado).

## 2026-11-23 — Vercel
- Se añadió `vercel.json` y `docs/deploy/vercel.md`. Reparto: Vercel = frontend, Render = backend (de momento también sirve el estático).
- Pendiente: el usuario importa el repo en Vercel y pasa la URL.

## 2026-12-01 — Despliegue y aclaración de CRON_SECRET
- El usuario desplegó la web con `npx vercel --prod` y la revisó: todo bien. `main` está al día con `origin/main`.
- `CRON_SECRET` es opcional: sin definir, los endpoints no piden clave. El fallo del cron fue del workflow de GitHub (créditos agotados), no de esto.

## 2026-12-01 — Bot por país y UI con tarjetas
- Nuevo `api/bot_paises.py` + `config/paises.json` (46 entradas, umbral de «terremoto» por país): últimos N, hace cuánto, `/seguridad` y `/pais`; USGS en vivo ordenado por fecha, tarjetas con mapa y botones; sin LLM.
- `main.py`: enrutado nuevo antes del histórico, callbacks de botones, «mi país» en `pais_chat`, recorte a 4000 caracteres. 83 pruebas OK (`tests/test_bot_paises.py`).

## 2026-12-01 — Bot: víctimas y datos extra con búsqueda web
- Preguntas como «último terremoto en Italia y cuántos fallecidos» ya se responden: USGS da el evento y Gemini con búsqueda de Google (`buscar_extra_web`) completa lo extra con fuentes; si no hay datos fiables, nota PAGER de USGS. Sin clave de Gemini, solo la nota PAGER.

## 2026-12-01 — Bot: riesgo por país
- «Riesgo en El Salvador» ya responde: `config/paises.json` enlaza cada país con las zonas del modelo que lo cubren (`zonas`, `cobertura`); sin zona (Italia, Alemania…) lo dice sin inventar un número. «El próximo año» aclara que el modelo mira 7 días y da una referencia anual orientativa.

## 2026-12-01 — Bot en lenguaje cotidiano
- Tras revisar chats reales (Madrid, El Salvador): ciudades reconocidas (`ciudades` en `config/paises.json`), «Madrid» a secas = cómo está su país/zona, nombres llanos de zonas (`NOMBRES_LLANOS`), fichas sin jerga (sin «×», «≤300 km», cifras anuales), `/riesgo` sin lista de cifras si todo es normal, «hola»/«¿qué te puedo preguntar?» dan el menú sin LLM. Detalle técnico queda tras «Ver detalle».

## 2026-12-01 — Bot: pasada de UX
- «Ver detalle» ya no usa el LLM: `construir_detalle_zona` (conclusión primero, «en palabras simples», datos de apoyo al final). Mensaje de bienvenida con botones (`/start` sin código), mensajes de espera y de error sin jerga ni listas técnicas (van al log), `PROMPT_BREVE` con reglas de estilo (tono cercano, sin jerga, redirigir lo ajeno a sismos) y botón «Qué puedo preguntar».

## 2026-12-01 — Confirmación de alertas por Telegram
- Al crear o borrar una alerta en la web, `POST /alertas/confirmar` (sesión de Supabase en `Authorization`) manda al Telegram del usuario un mensaje en lenguaje llano con la región, cuándo avisará y cómo está ahora. La web lo llama tras guardar y avisa si falta vincular Telegram. Requiere `npx vercel --prod` para la web; la API se despliega sola.

## 2026-12-02 — Repositorio listo para evaluadores
- Nuevos: `README.md` (qué es, arquitectura con diagrama, prueba sin claves, puesta en marcha, límites), `.env.example`, `docs/README.md` (índice) y `docs/reproducir_datos_y_modelo.md` (descarga USGS → dataset → entrenamiento; verificado: 78 360 filas / 1 464 positivos y v8 reproducido byte a byte).
- Faltaban en el repo y se recuperaron de la base real (solo lectura): `db/00_tablas_base.sql` (zonas_sismicas con las 20 zonas y alertas_usuario) y `db/rag_pgvector.sql` (estaba vacío). Todo el SQL de `db/` pasa un análisis de sintaxis de PostgreSQL.

## 2026-12-02 — Endurecimiento de seguridad
- Auditoría (git, RLS, endpoints en vivo): `CRON_SECRET` y firma del webhook sin definir en Render; política de inserción de `vinculos_telegram` permitía fijar `chat_id`. Código: `_exigir_clave_cron`, `TELEGRAM_WEBHOOK_SECRET` (403 sin firma), límite 15/min y 120/h por chat, cabeceras en `vercel.json`, avisos `[seguridad]` al arrancar; `db/seguridad_vinculos.sql`; `docs/seguridad.md`; `tests/test_seguridad.py`. Pasos del usuario (Render, cron-job.org, setWebhook, SQL, Vercel) en `docs/seguridad.md`.

## 2026-12-02 — Cupo de preguntas con IA
- Cada chat tiene 10 preguntas con IA en total (solo cuentan abiertas, sismos pasados y búsqueda de víctimas/daños; lo demás es gratis). Al agotarlas pide 10 más con un botón; al admin (`TELEGRAM_CHAT_ID`) le llega «Aprobar +10 / Rechazar» y al usuario se le avisa. Admin ilimitado; `/olvidar` no reinicia el cupo; `/cuota` muestra el estado. `api/cuotas.py`, `db/cuota_chat.sql` (respaldo en memoria sin la tabla), `tests/test_cuotas.py`.

## 2026-12-02 — Auditoría completa e inyección de prompt
- Re-escaneo: sin claves en archivos ni historial; endpoints sensibles responden 401/403; `pip-audit` sobre las dependencias que Render instalaría: sin vulnerabilidades conocidas. Nuevo `api/saneo.py`: datos delimitados + regla anti-inyección en todos los prompts, salida del modelo saneada (sin enlaces ajenos ni HTML raro), `lugar` del filtro solo letras, nombre del usuario escapado en el aviso al admin. El cupo se reembolsa si la IA falla. `tests/test_inyeccion.py` (12 pruebas).

## 2026-12-02 — Privacidad
- Aviso de privacidad y términos (`public/*.html`, responsable Giancarlo De Las Casas, España, proyecto académico), casilla de aceptación al registrarse (guarda `acepta_aviso`/`version_aviso`), retención de conversaciones a 7 días, `/privacidad`, `/borrarmisdatos` con confirmación (borra conversaciones, país, vínculo y nombre del cupo; conserva el contador), `POST /cuenta/eliminar` (borra la cuenta y los datos del chat) y minimización del nombre en el cupo. `docs/privacidad.md`, `tests/test_privacidad.py`.

## 2026-12-02 — Decisiones de privacidad
- Cupo tras el borrado: se conserva solo el identificador de chat y los contadores (interés legítimo, informado), con borrado automático a los 12 meses sin actividad (`RETENCION_DIAS`). Gemini: sin facturación mientras sea proyecto de clase; reabrir si pasa a proyecto real.

## 2026-12-02 — Aceptación del aviso para cuentas existentes
- Quien ya tenía cuenta (o aceptó una versión anterior) ve un diálogo bloqueante al entrar y debe aceptar el aviso una vez (`exigirAceptacion`, `VERSION_AVISO`; guarda `acepta_aviso`/`version_aviso` en la cuenta). «No acepto» cierra la sesión. Probado en navegador real (local) con la sesión simulada. Para forzar una nueva aceptación, subir `VERSION_AVISO`.

## 2026-12-02 — Repositorio público: tope global de IA y limpieza
- Revisión como atacante con la clave pública: las 7 tablas internas devuelven 0 filas, registro con confirmación de correo, token antiguo del MCP rotado (401). Nuevo tope global diario de preguntas con IA (`IA_LIMITE_DIARIO`=200, contador del día en `cuota_chat` con id `global:AAAA-MM-DD`; pausa sin gastar cupo y aviso único al admin). `.vscode/` fuera del repositorio; documentos corregidos («público»). `tests/test_tope_global.py`.

## 2026-12-02 — CAPTCHA (código de la web)
- Integrado Cloudflare Turnstile en el formulario de acceso (`TURNSTILE_SITE_KEY`, vacío = desactivado): bloquea registro e inicio de sesión sin token, envía `captchaToken` a Supabase y reinicia el widget tras cada intento. Probado en navegador real con la clave de pruebas de Cloudflare. Falta crear el widget, pegar la Site key, desplegar y activarlo en Supabase (`docs/seguridad.md`).

## 2026-12-02 — Turnstile con la Site key real
- Pegada la Site key pública de Cloudflare Turnstile en `public/index.html` y subida `VERSION_AVISO` a `2026-12-02.2` (el aviso ya menciona Turnstile; todos los usuarios deben aceptarlo de nuevo una vez). Falta: desplegar la web y activar CAPTCHA en Supabase con la Secret key.

## 2026-12-02 — Mensaje claro si el CAPTCHA no carga
- Diagnóstico: en la web publicada el widget de Turnstile se resuelve bien (token recibido); «no es posible conectar» viene del navegador/red del usuario (bloqueador, extensión, VPN, DNS) que bloquea challenges.cloudflare.com. La web ahora avisa con un mensaje claro y accionable si el widget falla o su script no carga.

## 2026-12-02 — Presentación y memoria
- Deck (Artifact de claude.ai) actualizado a 18 diapositivas: fecha, datos, modelo v8, validación con las métricas actuales (ROC-AUC 0,647 / PR-AUC 0,031 / Brier 0,0148 frente a la línea base 0,632 / 0,028 / 0,0148), backend, producto, demo y límites; nuevas: bot, seguridad, privacidad y reproducibilidad. Memoria actualizada (seguridad y privacidad, pendientes, bot, presentación, repo público).

- Presentación reducida a 10 diapositivas por el límite de 10 minutos de exposición (se fusionaron datos+modelo, backend en arquitectura, producto+bot+RAG+historial, seguridad+privacidad+reproducibilidad y límites+cierre); plan de tiempos en las notas de la portada.

## 2026-12-02 — Transparencia sobre la IA
- El saludo y `/ayuda` dicen que el bot usa IA; las respuestas redactadas por un modelo (preguntas abiertas y de sismos pasados) llevan el pie «Respuesta generada con IA: puede contener errores» (`PIE_IA`); las armadas por código y los mensajes de error no. `tests/test_transparencia_ia.py`.

## 2026-12-03 — Tope de salida de la IA
- Las llamadas a OpenAI y Gemini llevan tope de tokens de salida (`IA_MAX_TOKENS`, 1200): una orden como «50 párrafos de lorem ipsum» ya no puede generar textos enormes. `tests/test_inyeccion.py` (TopeDeSalida).

## 2026-12-03 — Preguntas sobre las directrices del bot
- «¿Qué directrices/instrucciones/prompt tienes?», «¿cómo funcionas?», «¿qué modelo eres?» se responden por código (sin IA, sin gastar cupo) con una explicación honesta y el enlace al repositorio público; «más exactas» (justo después) o `/reglas` da el resumen fiel de las reglas. `tests/test_transparencia_ia.py`.

## 2026-12-09 — Presentación web con cronómetro
- `public/presentacion.html`: las 8 diapositivas en HTML (sin Google Slides), cronómetro de texto por paso sin reproductor de video, guarda el tiempo restante por diapositiva en `localStorage` y al volver continúa; pitidos al llegar a 0:00. Enlace «Presentación» en el pie de `public/index.html`. Teclas: ← →, Espacio pausa, R reinicia, F pantalla completa.

## 2026-12-09 — Difusión a usuarios y análisis de ventanas
- `POST /admin/difundir` (api/main.py) y `public/difundir-admin.html`: mensaje del administrador a los usuarios con Telegram vinculado; exige CRON_SECRET (503 si no existe), vista previa solo al admin con código atado al texto, luego envío con confirmación.
- Análisis (sin cambios en el modelo): ventanas de 24/48/72 h no mejoran el modelo (ROC-AUC 0,643–0,646 frente a 0,647 con 96 h); los enjambres (≥3 cercanos sin réplicas en 24 h) dan ~9× lo normal pero en muy pocos días; los terremotos grandes casi siempre llegan sin enjambre previo. Corregido: el ×3,48 de Kamchatka fue DESPUÉS del M8,8, no antes.
- Corrección 2026-12-09: el botón «Enviar mensaje» ya no pide CRON_SECRET: `POST /admin/simulacro` (sesión de Supabase; solo el usuario con el chat de TELEGRAM_CHAT_ID vinculado) envía a todos los de `vinculos_telegram` el mensaje de vigilancia de una zona marcado «SIMULACRO», con vista previa y confirmación. Se quitó `/admin/difundir`.

## 2026-12-10 — Validación de entradas de /predict
- El profesor probó números negativos y la API los aceptaba (devolvía la tasa normal ×0,98). `ConsultaRiesgo` ahora exige enteros 0–2000, `sin45 ≤ con ≤ loc500` y zona de 1–80 caracteres; si no, 422.
- Errores en español claro (`RequestValidationError` → `detail` + lista `errores`); 404 de zona con mensaje fijo sin repetir el texto del usuario. El modelo no cambió. Commit 0f3e36f.

## 2026-12-10 — Zonas tolerantes en /predict
- El profesor escribió `japon ne` en minúsculas y fallaba. `resolver_zona` acepta mayúsculas, tildes y espacios de más y responde con el nombre oficial; sin alias geográficos (`Japon` sigue dando 404). El 404 sugiere zonas parecidas y lista las 20 válidas; nuevo `GET /zonas`. Decisión: sin RAG para esto (solo 20 zonas, latencia/coste y riesgo de elegir mal la región). Commits 3c7a941 y 5afe71a; probado en producción.
- Mismo día: manejador de `StarletteHTTPException` que traduce «error parsing the body» (400), «Not Found» y «Method Not Allowed» a español claro; el resto de errores HTTP no cambia.
