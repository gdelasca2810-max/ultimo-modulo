# Scripts de exploración (2026-11-30)

**Exploratorios, no forman parte de producción.** Resultados y conclusiones en `docs/exploracion_patrones_2026-11-30.md`. Ejecutar desde la raíz del repo.

Datos auxiliares (no versionados) en `data/exploracion/placas/`:
- `PB2002_plates.json`: placas de Bird (2003), p. ej. https://github.com/fraxen/tectonicplates (`GeoJSON/PB2002_plates.json`).
- `hist_*.csv` y `california/*.csv`: los generan `descargar_historia.py` y `desc_california.py` (USGS).

Requieren además `data/raw/usgs_catalogo_m25_2015_2026.csv` y `data/candidate/zona_dia_t3_reconstruido.csv` (`scripts/reconstruir_t3_usgs.py`).

| Orden | Script | Qué prueba |
|---|---|---|
| 1 | `rusia2.py` | 15 M6,5+ de Kamchatka un día antes + controles |
| 2 | `lunar_global.py` | fases lunares y sismos lejanos/antípoda |
| 3 | `silencio.py` | tasa 4 d / 30 d y silencio atípico |
| 4 | `placas_vecinas.py` | placas vecinas (genera `D_placas.pkl`) |
| 5 | `combinado.py` | modelo conjunto + astronomía + árboles (necesita 4) |
| 6 | `pequenos.py` | sismos M2,5–3,9 en 3 zonas |
| 7 | `descargar_historia.py` → `pequenos_epocas.py` | idem con 1990–2026 |
| 8 | `desc_california.py` → `california_pequenos.py` | California M ≥ 1,0 |
| 9 | `mezcla_por_zona.py` | mejor de cada teoría, mezclado y por zona (necesita 4) |
| 10 | `silencio_confirmacion.py` | confirmación independiente del silencio (1990–2014; descarga USGS) |
