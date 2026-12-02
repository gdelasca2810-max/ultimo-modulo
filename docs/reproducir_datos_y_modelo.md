# Reproducir los datos y el modelo desde cero

Los CSV (`data/`) y el catálogo crudo no se suben a git (pesan decenas de MB), pero todo se regenera con scripts del repositorio y con la API pública del USGS, **sin claves**. Ejecutar desde la raíz del repo, con `pip install -r api/requirements.txt`.

## 1. Catálogo crudo del USGS (~310 000 sismos M ≥ 2,5, 2015-2026)

```bash
python scripts/descargar_catalogo_usgs.py --start 2015-12-28 --end 2026-11-25 --minmag 2.5 \
    --out data/raw/usgs_catalogo_m25_2015_2026.csv
```

Divide el intervalo en tramos para respetar el límite de 20 000 eventos por consulta y escribe un `.meta.json` con los parámetros y la fecha de descarga. Puede tardar varios minutos. Parámetros usados originalmente: `eventtype=earthquake`, `minmag=2.5`.

## 2. Dataset por zona y día (78 360 filas = 20 zonas × ~3 918 días)

```bash
python scripts/reconstruir_t3_usgs.py
```

Lee el catálogo anterior y escribe `data/candidate/zona_dia_t3_reconstruido.csv` (≈ 12 s). Reglas (idénticas a las de producción, `api/features_t3.py`):

| Columna | Definición |
|---|---|
| `loc200_n96_con` | sismos M ≥ 4,0, profundidad 5–40 km, a ≤ 200 km del centro de la zona, en las 96 h previas |
| `loc200_n96_sin45` | igual con M ≥ 4,5 y **sin réplicas** (declustering Gardner-Knopoff) |
| `loc500_n96_con` | igual que `loc200_n96_con` pero a ≤ 500 km |
| `lat_n96_prof70_150` | M ≥ 4,5 a 70–150 km de profundidad, en las cajas laterales de la zona |
| `y_M65_7d` | objetivo: hay M ≥ 6,5 (sin réplicas) en la caja destino en los 7 días siguientes |

Las cajas de las 20 zonas están en `config/zonas_t3_historicas.json`.

**Comprobado (2026-12-02):** desde el catálogo descargado, el script produce 78 360 filas con 1 464 positivos, las mismas cifras que el dataset original. Contra el CSV histórico original coinciden `y_M65_7d` en 99,99 %, `loc200_n96_con` en 99,87 %, `loc200_n96_sin45` en 99,96 % y `loc500_n96_con` en 99,50 %; las diferencias se deben a revisiones posteriores del catálogo USGS.

## 3. Entrenar y evaluar

```bash
python api/train_t3_multiplicativo.py --solo-evaluar   # evalúa v7 sin escribir nada (~30 s)
python api/train_t3_multiplicativo.py                  # escribe api/modelo_sismos_v7.joblib
python api/train_t3_regional.py                        # entrena, compara y escribe api/modelo_sismos_v8.joblib
```

> `train_t3_regional.py` **no tiene opciones**: al ejecutarlo siempre entrena y sobrescribe `modelo_sismos_v8.joblib`. Es determinista: con los mismos datos reproduce byte a byte el modelo del repositorio (comprobado el 2026-12-02).

Métricas de referencia (partición temporal: entrena ≤ 2023, prueba ≥ 2024 con 7 días de hueco; 19 860 filas y 299 positivos):

| | ROC-AUC | PR-AUC | Brier |
|---|---|---|---|
| Línea base (tasa por zona) | 0,632 | 0,028 | 0,01484 |
| v7 multiplicativo | 0,655 | 0,035 | 0,01480 |
| v8 regional | 0,647 | 0,031 | 0,01481 |

`python scripts/generar_baseline_zona.py --dataset data/candidate/zona_dia_t3_reconstruido.csv` regenera `api/baseline_tasa_zona.json` (tasa histórica suavizada por zona, usada como línea base y como modo de respaldo `MODO_PREDICCION=baseline_zona`).

## 4. Criterios para desplegar un modelo

`api/criterios_despliegue.py` exige que el candidato no empeore a la línea base en Brier, AUC ni AP, que el bootstrap no muestre deterioro significativo, que use las mismas variables que `/vigilar` y que no tenga fugas ni variables prohibidas (lunares, estadísticos globales, identidad de zona). Si no cumple, **no se despliega**. El historial de modelos probados y descartados está en [`CONTINUIDAD_ML.md`](CONTINUIDAD_ML.md) y [`PLAN_PRODUCCION_MODELO.md`](PLAN_PRODUCCION_MODELO.md).

## 5. Limitaciones de la reproducción

- El catálogo USGS se revisa con el tiempo: una descarga nueva no coincide al 100 % con la original (≥ 99,5 % en las variables).
- Las cajas de las zonas fueron definidas por el generador original y están marcadas «a revisar»: reproducen la historia, pero no tienen validación sismológica independiente ([`definicion_geografica_zonas.md`](definicion_geografica_zonas.md)).
- Las exploraciones de `scripts/exploracion/` (lunar, silencio sísmico, placas…) son opcionales y necesitan datos auxiliares; ver `scripts/exploracion/README.md`.
