# Pendientes y estado

## Hecho (2026-11-24)
- [x] RLS y Telegram por usuario (`db/seguridad_y_telegram.sql`).
- [x] RAG con pgvector funcionando (`db/rag_pgvector.sql`, `/rag/ingestar`).
- [x] Historial de 90 763 sismos M4.5+ desde 2015 y consultas del bot con fuente indicada (`db/sismos_historicos.sql`).
- [x] Bot con OpenAI (`gpt-6-luna`) y respaldo en Gemini.
- [x] Vercel ya no compila `api/` (`.vercelignore`).
- [x] Deck de 14 diapositivas rellenado (nombre, fecha, métricas, RAG, historial).
- [x] Web rediseñada: mapa en vivo, top 3, tabla ordenable y paginada, lenguaje simple.
- [x] Documentación del modelo (`docs/modelo_ml.md`).

## Para que la web muestre el riesgo de hoy (completado)
- [x] Ejecutar `db/zonas_riesgo_hoy.sql` en Supabase.
- [x] Despliegue de Render verificado y `/vigilar` ejecutado (modelo v7 activo, llena multiplicador y probabilidad a 300 km).
- [x] Desplegar la web: `npx vercel --prod` ejecutado.

## Web: tablero y panel plegable (2026-12-01)
- [x] Desplegado con `npx vercel --prod` y revisado por el usuario el 2026-12-01 (tablero, panel plegable, carrusel, botón del bot): todo bien.
- [ ] Probar con sesión iniciada y con alguna región en alerta (hoy todas salen ≈1,0×).
- [ ] Opcional: mostrar los nombres en la vista «Mundo» y un selector «hoy / hace 7 días».

## Repositorio público (2026-12-02)
- [ ] CAPTCHA: el código de la web ya está (Cloudflare Turnstile); falta crear el widget, pegar la Site key en `public/index.html`, desplegar y activarlo en Supabase (pasos en `docs/seguridad.md`). Después, ajustar Authentication > Rate Limits.
- [ ] OpenAI: límite de gasto mensual (el tope global diario de IA es la primera barrera, `IA_LIMITE_DIARIO` en Render).

## Privacidad (2026-12-02)
- [ ] `npx vercel --prod` para publicar `privacidad.html`, `terminos.html`, el cuadro de aceptación y «Eliminar mi cuenta».
- [ ] Probar en la web: crear cuenta sin marcar la casilla (debe pedirla) y marcándola; «Eliminar mi cuenta» con una cuenta de prueba.
- [ ] Probar en Telegram: `/privacidad`, `/borrarmisdatos` (con Cancelar y con Sí, borrar).
- [x] Gemini: decidido no activar facturación mientras sea proyecto de clase (el aviso lo advierte). **Reabrir si pasa a proyecto real:** activar facturación en Gemini y revisar OpenAI.

## Cupo de preguntas con IA (2026-12-02)
- [ ] Ejecutar `db/cuota_chat.sql` en Supabase (sin la tabla el cupo vive en memoria y se reinicia con el servicio).
- [ ] Probar en Telegram: gastar el cupo con otra cuenta, pulsar «Pedir 10 más» y aprobar desde el chat del admin.
- [ ] Rotar la clave de OpenAI y ponerle límite de gasto mensual (el cupo limita a los usuarios, no el gasto total).

## Bot por país (2026-12-01)
- [x] `db/pais_chat.sql` ejecutado, bot desplegado en Render y RAG re-ingestado (16 fragmentos); fragmento viejo «Preparación» borrado (2026-12-01).
- [ ] Probar en Telegram tras el despliegue en Render: «¿cuál fue el último terremoto en mi país?», «los 3 últimos en Italia», «hace cuánto no hay un terremoto en Chile», «qué hacer antes, durante y después».
- [ ] Opcional: registrar `/pais` y `/seguridad` en BotFather.

## Bot (2026-11-30)
- [ ] Ejecutar `db/memoria_chat.sql` en Supabase (sin la tabla el bot funciona, pero sin memoria).
- [ ] Probar en Telegram: «¿hubo un sismo fuerte ayer?» y «mira las 96 horas un día antes de ese sismo».

- [ ] Opcional: registrar los comandos en BotFather (`/setcommands`): riesgo, zona, zonas, ayuda, olvidar.
- [ ] Geometría: el M7,4 de Attu (51,8°N 177,1°E) cae justo al oeste de la caja de `Alaska/Aleutianas` (empieza en 180°). Decidir con criterio sismológico si se amplía la caja.

## Exploración de indicadores (2026-11-30)
- [x] Silencio sísmico confirmado con 1990–2014: no se replica en Tonga (0,95) e inconcluso en Chile/Perú. Ver `docs/exploracion_patrones_2026-11-30.md`.

## Seguridad
- [ ] **Definir `MCP_AUTH_TOKEN` en Render con un valor nuevo** (el código ya no tiene valor por defecto; el antiguo `sismo_evaluador_2026` sigue en el historial de git: considerarlo público). Sin la variable, el MCP remoto responde 401.
- [ ] Regenerar la clave de OpenAI (se pegó en un chat) y poner límite de gasto mensual.
- [ ] Revisar que no haya claves en el historial de conversación o en el repo.
- [x] **Verificación 2026-12-03 (working tree actual, no el historial completo de git):** `data/zona_dia_11a.csv` no está trackeado (`git ls-files` vacío, sin commits); sin coincidencias de claves OpenAI/Gemini/Supabase/JWT hardcodeadas en `.py/.html/.json/.yml/.sql/.md`. Sigue sin verificar el **historial** de git (el token antiguo del MCP mencionado arriba sigue ahí) y sin confirmar si las claves de Render/Supabase ya se rotaron.

## Producto
- [ ] Probar la web con sesión iniciada en móvil (bloque de alertas, Telegram, pasos).
- [ ] Alertas de prueba a 0.5x: dejar solo las que se quieran mantener.
- [ ] Fichas de terremotos famosos para el RAG (Tohoku 2011, Chile 2010, Nepal 2015, Turquía 2023) en `rag/conocimiento/`.
- [ ] Comprobar que el cron horario corre (la web mostró datos de hace 26 h). El 2026-11-25 el job de las 16 h falló por respuesta demasiado grande (posible arranque en frío de Render): añadir job de calentamiento a las 15:50 contra `/docs`, activar reintentos.
- [ ] **Seguridad (2026-12-02, ver `docs/seguridad.md`):** definir `CRON_SECRET` y `TELEGRAM_WEBHOOK_SECRET` en Render; añadir `?key=` a la URL de `/vigilar` en cron-job.org; re-registrar el webhook con `secret_token`; ejecutar `db/seguridad_vinculos.sql` en Supabase; `npx vercel --prod` para las cabeceras. Hasta entonces `/vigilar`, `/historial/cargar`, `/rag/ingestar` y el webhook están abiertos.
- [ ] Regenerar `data/zona_dia_11a.csv` o documentar cómo obtenerlo para poder reentrenar.

## Presentación
- [x] Deck reducido a 10 diapositivas (10 minutos de exposición) el 2026-12-02, con métricas actuales del modelo v8, producto y bot, seguridad y privacidad; plan de tiempos en las notas de la portada; revisadas visualmente la 4, 6, 7, 8 y 10.
- [ ] Revisar las diapositivas 2, 3, 5, 6 y 9 (no se tocaron o no se vieron) y ensayar con cronómetro.
- [ ] Ensayar la demo con Render despierto (abrir `/health` 2 minutos antes).
- [ ] Actualizar capturas de la web nueva y del bot (plan B si falla la red).

## Temporal para la demo del 9/12 (Módulo 10)
- [ ] **Quitar después de la presentación:** endpoint `GET/POST /demo/probar-alerta` (`api/main.py`) y la página `public/demo-admin.html`. Envían una alerta real de una zona a un chat_id elegido a mano (protegido con `CRON_SECRET`); no afectan las alertas de otros usuarios, pero no deben quedar en el repo público más tiempo del necesario.

## Decisiones pendientes
- [ ] Qué commitear: `.vscode/`, `AGENTS.MD`. El workflow `vigilancia_sismica.yml` NO.

## GitHub Actions
- [ ] **2026-12-01 (pedírselo a Claude):** el workflow `vigilancia_sismica.yml` está desactivado desde 2026-11-30 (cuenta bloqueada por facturación; mandaba correos de fallo). Decidir si se reactiva: recomendado NO, salvo que `agente/vigilante.py` pase a llamar solo a `/vigilar`. Ver memoria `project_workflow_github_desactivado_2026-11-30`.
