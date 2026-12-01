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

## Bot por país (2026-12-01)
- [ ] Ejecutar `db/pais_chat.sql` en Supabase (sin la tabla el bot funciona, pero pregunta el país cada vez).
- [x] Umbrales y cajas de `config/paises.json` revisados con USGS (2016-2026): las cajas se salían a países vecinos, así que cada país tiene `lugar` (filtro por nombre del lugar de USGS) y se bajó el umbral en países de poca sismicidad (El Salvador, Nepal, Honduras, Portugal, Rep. Dominicana, Nueva Zelanda). Añadir países copiando una línea.
- [ ] Re-ingestar el RAG (`/rag/ingestar`) tras ampliar `rag/conocimiento/que_hacer.md`; queda un fragmento viejo «Preparación» en la tabla `conocimiento` (borrarlo a mano).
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

## Producto
- [ ] Probar la web con sesión iniciada en móvil (bloque de alertas, Telegram, pasos).
- [ ] Alertas de prueba a 0.5x: dejar solo las que se quieran mantener.
- [ ] Fichas de terremotos famosos para el RAG (Tohoku 2011, Chile 2010, Nepal 2015, Turquía 2023) en `rag/conocimiento/`.
- [ ] Comprobar que el cron horario corre (la web mostró datos de hace 26 h). El 2026-11-25 el job de las 16 h falló por respuesta demasiado grande (posible arranque en frío de Render): añadir job de calentamiento a las 15:50 contra `/docs`, activar reintentos.
- [ ] Opcional (no es un fallo): definir `CRON_SECRET` en Render. Sin la variable, `/vigilar`, `/historial/cargar` y `/rag/ingestar` no piden clave (`api/main.py`); definirla solo evita que un tercero las lance. Si se define, añadir `?key=` en la URL de cron-job.org.
- [ ] Regenerar `data/zona_dia_11a.csv` o documentar cómo obtenerlo para poder reentrenar.

## Presentación
- [ ] Revisar visualmente las diapositivas nuevas (RAG, historial, 6 y 7 reescritas).
- [ ] Ensayar la demo con Render despierto (abrir `/health` 2 minutos antes).
- [ ] Actualizar capturas de la web nueva.

## Decisiones pendientes
- [ ] Qué commitear: `.vscode/`, `AGENTS.MD`. El workflow `vigilancia_sismica.yml` NO.

## GitHub Actions
- [ ] **2026-12-01 (pedírselo a Claude):** el workflow `vigilancia_sismica.yml` está desactivado desde 2026-11-30 (cuenta bloqueada por facturación; mandaba correos de fallo). Decidir si se reactiva: recomendado NO, salvo que `agente/vigilante.py` pase a llamar solo a `/vigilar`. Ver memoria `project_workflow_github_desactivado_2026-11-30`.
