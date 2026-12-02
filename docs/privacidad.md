# Privacidad y cumplimiento (documento interno)

Texto público: [`public/privacidad.html`](../public/privacidad.html) y [`public/terminos.html`](../public/terminos.html) (se publican con la web). Responsable: Giancarlo De Las Casas, España, Giancarlo_2810@hotmail.com. Proyecto académico, sin ánimo de lucro. *Esto es una guía práctica, no asesoría legal.*

## Inventario de datos (registro de tratamientos simplificado)

| Dato | Dónde | Finalidad | Base | Retención |
|---|---|---|---|---|
| Correo, contraseña (hash), fecha y versión del aviso aceptado | Supabase Auth (`auth.users`, UE-Irlanda) | Cuenta | Contrato / consentimiento | Hasta eliminar la cuenta |
| Alertas (zona, umbral) | `alertas_usuario` | Enviar avisos | Contrato | Hasta eliminar la cuenta |
| ID de chat y código de vinculación | `vinculos_telegram` | Enviar avisos al Telegram | Contrato | Hasta eliminar la cuenta o `/borrarmisdatos` |
| Mensajes del usuario y respuestas del bot | `memoria_chat` | Entender seguimientos («¿y en Chile?») | Consentimiento | **7 días** (borrado automático en cada escritura) |
| País elegido | `pais_chat` | «Mi país» | Contrato | Hasta cambiarlo o borrar datos |
| Contador de preguntas con IA; nombre y @usuario solo mientras hay una solicitud pendiente | `cuota_chat` | Evitar abusos / coste | Interés legítimo | Contador: se conserva a propósito pero máximo 12 meses sin actividad (`RETENCION_DIAS`, borrado automático); nombre: se borra al resolver o al pedir el borrado |
| IP y registros técnicos | Render, Vercel, Supabase | Seguridad | Interés legítimo | Según cada proveedor |

## Encargados y transferencias

Supabase (UE), Render, Vercel, Telegram, OpenAI, Google (Gemini). Al cargar la web: Google Fonts, cdnjs, jsDelivr y Esri ven la IP del visitante. A OpenAI/Gemini solo se envía el texto de la pregunta, extractos recientes de la conversación (máx. 600 caracteres por turno, 8 turnos) y datos públicos de sismos; nunca claves ni correos.

**Decisión tomada (2026-12-02):** al ser un proyecto de clase no se activa facturación en Gemini; el aviso advierte que el plan gratuito puede usar los datos para mejorar productos de Google. **Si el proyecto pasa a ser real:** activar facturación en Gemini (o cambiar de proveedor), revisar los términos de la API de OpenAI y reevaluar la base legal.

**Cupo tras el borrado (decisión tomada):** se conserva solo el identificador de chat y los contadores (interés legítimo: evitar abusos y coste), informado en el aviso, y se elimina tras 12 meses sin actividad. Sin nombre ni mensajes.

## Cómo se atienden los derechos

| Derecho | Vía | Implementación |
|---|---|---|
| Supresión (bot) | `/borrarmisdatos` (pide confirmación) | `borrar_datos_chat` en `api/main.py` |
| Supresión (cuenta) | Pie de la web, «Eliminar mi cuenta» | `POST /cuenta/eliminar`: borra el usuario (cascada a alertas y vínculo) y los datos de su chat |
| Olvidar la conversación | `/olvidar` | `olvidar_memoria` |
| Acceso, rectificación, portabilidad, oposición | Correo del responsable; respuesta en ≤ 1 mes | Consultar en Supabase con `chat_id` o correo y enviar una copia |

Para atender un acceso: `select * from memoria_chat where chat_id = '<id>'` (y `pais_chat`, `cuota_chat`, `vinculos_telegram`, `alertas_usuario`). Verifica la identidad del solicitante (p. ej. que escriba desde el correo de su cuenta).

## Si hay una brecha de datos

1. Contener: rotar claves afectadas (Render, Supabase, Telegram, OpenAI/Gemini) y revocar sesiones.
2. Evaluar qué datos y cuántas personas afecta (los correos y las conversaciones son lo sensible).
3. Si hay riesgo para las personas, notificar a la AEPD en **72 horas** (sede.aepd.es) y avisar a los afectados.
4. Registrar qué pasó, qué se hizo y cómo se evitará.

## Revisión periódica

- Si se añade analítica, publicidad o un proveedor nuevo: actualizar el aviso (y mostrar banner de cookies si procede).
- Si el servicio gana usuarios en otros países: revisar sus leyes locales (p. ej. México, Colombia, Chile, Argentina, Perú, Brasil).
- Cambiar la fecha del aviso y `version_aviso` (en `public/index.html`) cuando cambie el texto.
