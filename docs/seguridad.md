# Seguridad

## Qué se protege y cómo

| Riesgo | Protección | Dónde |
|---|---|---|
| Claves en el repositorio | Todo por variables de entorno; `.env*` ignorado (solo se versiona `.env.example`). Revisado el historial de git: sin claves reales | `.gitignore`, `.env.example` |
| Leer o editar datos de otros usuarios | RLS en las 7 tablas; alertas y vínculos solo visibles para su dueño; tablas internas sin políticas (solo la API con la clave de servicio) | `db/*.sql` |
| Vincular el chat de otra persona | La política de inserción de `vinculos_telegram` exige `chat_id is null`: solo el servidor lo escribe | `db/seguridad_vinculos.sql` |
| Lanzar `/vigilar`, `/historial/cargar` o `/rag/ingestar` sin permiso | Con `CRON_SECRET` definido exigen `?key=`; comparación en tiempo constante | `api/main.py` (`_exigir_clave_cron`) |
| Mensajes falsos al webhook de Telegram | Con `TELEGRAM_WEBHOOK_SECRET` definido se exige la cabecera `X-Telegram-Bot-Api-Secret-Token` (403 si no coincide) | `api/main.py` (`_firma_webhook_valida`) |
| Gastar créditos de IA o inundar el bot | Límite por chat: 15 mensajes/min y 120/h (configurable); avisa una sola vez | `api/main.py` (`_limite_chat`) |
| Gasto en IA por usuario | Cupo de 10 preguntas con IA por chat (solo cuentan las que usan IA; lo demás es gratis). Al agotarlo el usuario pide 10 más y el admin (`TELEGRAM_CHAT_ID`) aprueba o rechaza con botones en su Telegram; el admin no tiene límite; `/olvidar` no reinicia el cupo | `api/cuotas.py`, `db/cuota_chat.sql` |
| MCP remoto | Token Bearer (`MCP_AUTH_TOKEN`); sin token responde 401 | `api/main.py` |
| `/alertas/confirmar` | Valida la sesión de Supabase; el texto sale de la base, no del cliente | `api/main.py` |
| Clic-jacking, sniffing, fuga de referer | Cabeceras en Vercel | `vercel.json` |

Sin `CRON_SECRET` o `TELEGRAM_WEBHOOK_SECRET` el servidor arranca igual pero escribe un aviso `[seguridad]` en el log: esas protecciones son opcionales para poder ejecutar el proyecto en local, y **obligatorias en producción**.

## Lista de comprobación para producción

1. Render: definir `CRON_SECRET`, `TELEGRAM_WEBHOOK_SECRET` y `MCP_AUTH_TOKEN` (valores largos y aleatorios, p. ej. `python -c "import secrets; print(secrets.token_urlsafe(32))"`).
2. cron-job.org: añadir `?key=<CRON_SECRET>` a la URL de `/vigilar`.
3. Telegram: volver a registrar el webhook con `secret_token` (README, paso 4) y comprobar con `getWebhookInfo`.
4. Supabase: ejecutar `db/seguridad_vinculos.sql` y `db/cuota_chat.sql` (sin esta última el cupo funciona, pero se reinicia con el servicio).
5. Rotar cualquier clave que se haya pegado en un chat o documento, y poner límite de gasto mensual en OpenAI.
6. Vercel: `npx vercel --prod` para publicar las cabeceras nuevas.
7. Supabase > Authentication: confirmación de correo, límites de registro y, si hay muchos usuarios, CAPTCHA.

## Límites conocidos

- El límite por chat vive en memoria: se reinicia con el servicio y no se comparte entre instancias.
- La API admite cualquier origen (CORS abierto): no usa cookies, pero conviene restringirlo si se añade un dominio propio.
- Los mensajes de los usuarios del bot se guardan 30 días (`memoria_chat`) y parte se envía a Gemini/OpenAI para responder; revisar las condiciones del plan de cada proveedor.
- Historial de git: el antiguo token del MCP (`sismo_evaluador_2026`) sigue en commits antiguos; está rotado, pero hay que limpiar el historial antes de publicar el repositorio.
