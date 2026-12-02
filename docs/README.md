# Documentación

Empieza por el [`README.md`](../README.md) de la raíz (qué es, arquitectura, cómo probarlo y replicarlo). Esta página ordena el resto.

## Entender el proyecto
| Documento | Para qué |
|---|---|
| [`brief.md`](brief.md) | Problema, usuarios, alcance y qué queda fuera |
| [`arquitectura.md`](arquitectura.md) | Piezas, flujo de datos, usuarios y RLS, RAG, bot y variables de entorno |
| [`modelo_ml.md`](modelo_ml.md) | El modelo explicado en simple, métricas y límites |

## Modelo y datos (para quien quiera auditar o reproducir)
| Documento | Para qué |
|---|---|
| [`reproducir_datos_y_modelo.md`](reproducir_datos_y_modelo.md) | **Regenerar datos y reentrenar paso a paso** |
| [`regla_target_m65_7d.md`](regla_target_m65_7d.md) | Definición exacta del objetivo (M ≥ 6,5 en 7 días) |
| [`diccionario_dataset_modelo.md`](diccionario_dataset_modelo.md) | Columnas del dataset |
| [`definicion_geografica_zonas.md`](definicion_geografica_zonas.md) · [`zonas_modelo.csv`](zonas_modelo.csv) | Las 20 zonas y sus cajas |
| [`auditoria_datos_modelo.md`](auditoria_datos_modelo.md) · [`contraste_usgs_2026-11-25.md`](contraste_usgs_2026-11-25.md) | Auditoría de datos, fugas y contraste con USGS |
| [`PLAN_PRODUCCION_MODELO.md`](PLAN_PRODUCCION_MODELO.md) · [`CONTINUIDAD_ML.md`](CONTINUIDAD_ML.md) | Historia de modelos probados, descartados y desplegados |
| [`exploracion_patrones_2026-11-30.md`](exploracion_patrones_2026-11-30.md) | 9 ideas probadas (fase lunar, silencio sísmico, etc.): ninguna mejora al modelo |

## Despliegue
- [`deploy/render.md`](deploy/render.md) — API y bot
- [`deploy/vercel.md`](deploy/vercel.md) — web

## Gestión del proyecto
- [`seguridad.md`](seguridad.md) — protecciones, modelo de amenazas e inyección de prompt
- [`privacidad.md`](privacidad.md) — inventario de datos, derechos de los usuarios y plan ante brechas
- [`todo.md`](todo.md) — pendientes y estado
- `claude/` — reglas de trabajo con el asistente de IA (Claude Code); no hacen falta para ejecutar el proyecto
