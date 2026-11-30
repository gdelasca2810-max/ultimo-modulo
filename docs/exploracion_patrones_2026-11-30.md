# Exploración de posibles indicadores de sismos fuertes (2026-11-30)

**Estado: exploratorio. Nada de esto está en producción ni cambia el modelo (v7/v8).** Se probó si alguna idea adicional anticipa un M6,5+ en los 7 días siguientes, además de lo que ya usa el proyecto (actividad local M4,0+ en las últimas 96 h).

## Conclusión corta
- **Ninguna idea probada mejora de forma demostrable al modelo actual.** Ni sola, ni mezclada, ni por zona.
- Lo único que predice con solidez es lo que ya usa el proyecto: la actividad reciente cercana, sobre todo tras un megaterremoto (secuelas y enjambres). Los sismos fuertes aislados llegan casi siempre **sin señal previa** en estos datos.
- La única pista débil, el **silencio sísmico** (menos sismos de lo normal en 4 días) en Tonga/Kermadec/NZ y Chile/Perú, **no se confirmó** con 23 años de datos independientes (1990–2014): ver punto 8.
- Mensaje honesto para la presentación: el sistema es una **vigilancia de secuelas y enjambres**, no un aviso de sismos aislados.

## Método (común a todas las pruebas)
- Objetivo: `y_M65_7d` (M6,5+ sin réplicas en la caja de destino en los 7 días siguientes), 20 zonas, 78.360 zona-días (2016–2026), 1.464 con evento. Variantes con M6,0+ y M5,5+ donde se indica.
- Comparación contra la **tasa normal de cada zona** («observado/esperado»; 1,00 = sin efecto), con IC95 por **bootstrap de bloques mensuales** (los días seguidos no son independientes).
- Con muchos contrastes se anota el nº esperado por azar y, cuando procede, IC más estrictos o **permutaciones temporales** (desplazar las variables en el tiempo para romper su alineación real).
- Modelos combinados: regresión logística con *offset* de la tasa de zona y regularización L2; entrenado hasta 2023 y evaluado en 2024+ (como los criterios de despliegue), o dejando un año fuera.
- Scripts en `scripts/exploracion/` (ver su README). Datos auxiliares no versionados.

## Resultados por idea

### 1. Los 15 sismos M6,5+ de Kamchatka/Kuriles, un día antes (96 h previas)
- Solo **1 de 15** tuvo alerta del proyecto (2025-08-03, M6,8, réplica grande del M8,8: multiplicador 9,0×, 25 sismos sin réplicas). Los otros 14 llegaron con 0,98× y sin sismos cercanos.
- Frente a los 3.948 días de control (2,5 % con M6,5+ después): la alerta marca 6 días con 67 % de acierto (casi todos de esa secuencia), pero **detecta 1/15**. ≥1 sismo sin réplicas a ≤300 km: 3/15 (385 días). M5+ en la caja ≥2: 4/15, solo 1,7 veces lo normal.
- Los M6,7 de Yelizovo (28-nov-2026, 191 km) y M7,4 de Attu (30-nov-2026) también llegaron sin señal (0,98×).

### 2. Fases lunares, sismos «al otro lado del mundo» (20 zonas)
| Característica | Observado/esperado | IC95 |
|---|---|---|
| 8 tramos de fase lunar | 0,91 – 1,08 | todos incluyen 1 |
| Sizigia (≤2 d de luna nueva/llena) | 0,97 | [0,80 – 1,14] |
| M5+ a >3000 km, cuartiles | 0,97 – 1,04 | incluyen 1 |
| M5+ en la región opuesta (≥17000 km), ≥3 | 0,81 | [0,52 – 1,11] |
| M6,5+ lejano (>3000 km) en 96 h | 1,07 | [0,83 – 1,33] |

### 3. Tasa de 4 días frente a 30 días y silencio sísmico
- Tasa 4 d / 30 d (caja destino, M4+ sin réplicas): todos los grupos incluyen 1 (silencio 1,02 [0,61–1,40]; ráfaga 1,19 [0,75–1,69]).
- **Silencio atípico** (menos sismos en 4 d de lo esperado por el último año; Poisson p ≤ 0,05; solo zonas-días con ≥3 esperados): **1,72 [0,99 – 2,52]** (408 filas, 31 positivos); p ≤ 0,01: 1,24 [0,00–2,64]. Misma dirección en las dos mitades de años (1,47 y 1,87) pero IC que incluyen 1.
- Concentrado: de 36 positivos en silencio, **27 en Tonga/Kermadec/NZ y 9 en Chile/Perú; 0 en las otras 5 zonas**, incluida Kamchatka. ~199 episodios independientes (no 408).
- En Kamchatka, solo 1 de 15 M6,5+ tuvo un silencio claro (2021-03-16, p=0,08).

### 4. Placas vecinas (modelo PB2002, Bird 2003)
- Sismos de placas vecinas a 500–3000 km, 7 días previos, 9 combinaciones magnitud × profundidad + total. **29 contrastes, ninguno con IC95 que excluya 1** (rango 0,84–1,32). Se esperaban 1–2 por azar.
- Límite: «vecinas» es amplio en las zonas del Pacífico (la placa Pacífica toca a casi todas).

### 5. Modelo combinado (todas las ideas a la vez + astronomía)
Variables: sísmicas locales (S), silencio/tasa (Q), placas (P), mundo/antípoda (W), astronomía (A: distancia Luna–Tierra con perigeo, Sol–Tierra, marea combinada, fase; Meeus de baja precisión, comprobada con el perigeo del 17-oct-2024). Test 2024+ (299 positivos), frente a la tasa de zona:

| Modelo | AUC | ΔAUC | IC95 |
|---|---|---|---|
| S (≈ actual) | 0,643 | +0,011 | [+0,004, +0,019] |
| S+Q | 0,643 | +0,011 | [+0,005, +0,019] |
| S+P | 0,641 | +0,009 | [+0,002, +0,018] |
| S+W | 0,642 | +0,010 | [+0,003, +0,018] |
| S+A | 0,638 | +0,006 | [−0,004, +0,014] |
| solo nuevas (Q+P+W+A) | 0,632 | −0,001 | [−0,010, +0,006] |
| **todo (S+Q+P+W+A)** | 0,638 | +0,005 | [−0,005, +0,015] |
| árboles con todo (usa la tasa de zona) | 0,658 | +0,026 | [−0,007, +0,052] |

La validación cruzada eligió la regularización más fuerte de la rejilla en todos los modelos (todo se encoge hacia la tasa de zona). Añadir variables **empeora** frente a S (−0,005 [−0,015, +0,002]); los pesos astronómicos son ≈0.

### 6. Sismos pequeños (M < 4)
- USGS global solo trae sismos M2,5–3,9 en cantidad en 3 zonas con red local: Alaska (48.325 en 11 años), Antillas/Puerto Rico (24.748) y Costa O EEUU (19.301); en las otras 17 casi ninguno (no es que no ocurran: USGS no los ve).
- Ampliado a 1990–2026: 65 sismos M6,5+ en las 3 zonas. Exceso de sismos pequeños (Poisson p ≤ 0,01) por distancia (≤100/100–300/300–500 km), profundidad y ventanas 4/7/14/30 d: **56 contrastes, ninguno con IC95 > 1**. Solo 5/65 casos fuertes tenían >2× lo normal en 4 d, frente al 7,3 % de todos los días. Los excesos grandes ocurrieron **después** de otro sismo mayor (Ridgecrest 2019, junio de 2005, Joshua Tree/Petrolia 1992).
- **California a M ≥ 1,0** (790.902 sismos, 2000–2026; bandas M1,0–1,4, 1,5–1,9, 2,0–2,4, 2,5–3,9): 132 contrastes, **ninguno** con IC95 > 1 (se esperaban ~7). M1,0–1,4: ratios ≤ 1,0. Única pista: profundidad ≥15 km, 4–7 d: 4,45 [0,75 – 9,35] (M6,5+), dominada por Ridgecrest 2019; con control «sin M5+ previo» 2,6 [0,0 – 6,7]. De 21 M6,0+, casi todos llegaron con los sismos pequeños al 80–115 % de lo normal; el M6,4 de Ridgecrest (precursor del M7,1) tenía 107 frente a 83 normales el día antes.
- Alaska/Aleutianas (red con peor cobertura) y las zonas fuera de EE. UU. no se probaron a M < 2,5.

### 7. Mejor de cada teoría, mezclado y por zona
Variables elegidas (la pista más fuerte de cada familia, lista fija): S + {silencio, tasa 4d/30d} + {placas: total y M6+ intermedio} + {M6,5+ lejano, antípoda} + {sizigia, perigeo}. Por zona, validación dejando un año fuera, contra S; significación con 24 desplazamientos temporales aleatorios (λ elegido como el más favorable a la mezcla).

- Mejoran 9 de 20 zonas; con alineación al azar la media es 9,0 (rango 5–12). **No supera al azar.**
- Mejor zona: Japón Nankai (+22,7, pero solo 7 positivos); p(máximo entre zonas) = 0,20–0,24.
- Zonas con p = 0,04 (mínimo posible con 24 permutaciones): S+Q en **Chile/Perú** y **Tonga**; mezcla en **Japón NE** y **Salomón/Vanuatu**. Con 40 contrastes se esperan ~2 por azar; salen 4. Y la mezcla **empeora** claramente en otras (PNG −11,8; Filipinas Mindanao −4,6).
- Que el silencio reaparezca en Tonga y Chile/Perú coincide con la pista del punto 3, pero son los mismos datos (2016–2026): no es confirmación independiente.

### 8. Confirmación independiente del silencio (1990–2014)
Regla fijada antes de mirar los datos nuevos: silencio = sismos M4,0+ sin réplicas en 4 días con p ≤ 0,05 (Poisson, cola inferior) frente al último año, solo con ≥3 esperados; objetivo M6,5+ (y M6,0+) en los 7 días siguientes; se compara con el resto de días medibles de la misma zona. Catálogo USGS M4,0+ de 1990–2014 (`scripts/exploracion/silencio_confirmacion.py`). La parte 2016–2026 con el mismo código reproduce la pista, lo que valida el método.

| Zona | Periodo | Días en silencio | M6,5+ después | P en silencio vs resto | Razón | IC95 |
|---|---|---|---|---|---|---|
| Tonga/Kermadec/NZ | **1990–2014 (independiente)** | 338 | 25 | 7,4 % vs 7,8 % | **0,95** | [0,46 – 1,53] |
| Tonga/Kermadec/NZ | 1990–2014, objetivo M6,0+ | 338 | 69 | 20,4 % vs 22,1 % | 0,92 | [0,68 – 1,20] |
| Tonga/Kermadec/NZ | 2016–2026 (ya visto) | 212 | 27 | 12,7 % vs 6,7 % | 1,91 | [1,00 – 3,04] |
| Chile/Perú | **1990–2014 (independiente)** | 69 | 4 | 5,8 % vs 5,0 % | 1,16 | [0,00 – 3,76] |
| Chile/Perú | 2016–2026 (ya visto) | 121 | 9 | 7,4 % vs 2,3 % | 3,26 | [0,66 – 8,02] |

- **Tonga: no se replica.** En 23 años independientes el silencio no anticipa nada (0,95 y 0,92). La pista de 2016–2026 fue una coincidencia de ese periodo, o un efecto que no es estable en el tiempo.
- **Chile/Perú: inconcluso.** Solo 4 eventos tras 69 días en silencio; el intervalo [0,00 – 3,76] no permite afirmar ni descartar nada. La dirección coincide con 2016–2026, pero es la misma situación de pocos episodios.
- **Conclusión:** el silencio sísmico no queda como indicador. Se cierra la línea salvo que haya catálogos más completos de Chile/Perú.

## Límites generales
- Potencia baja: la mayoría de las zonas tiene pocos episodios independientes de M6,5+ (los positivos se agrupan en secuencias). Efectos pequeños o moderados no se detectarían.
- Un solo objetivo (M6,5+ en 7 días) y ventanas fijas (96 h, 7 d). No se probaron objetivos M6,0+ de forma sistemática, ni interacciones fuera de los árboles.
- Los umbrales (3000 km, 17000 km, p ≤ 0,01…) se fijaron a priori pero son arbitrarios; probar más combinaciones sobre los mismos datos aumenta el riesgo de falsos hallazgos.
- Cobertura de sismos pequeños: depende de la red y cambia con los años (p. ej. Alaska: 913/año en 1992 → 5.243 en 2020).
- La regla del proyecto de **no usar variables lunares/astronómicas** queda respaldada por estos resultados.

## Pendiente (si se quiere seguir)
1. Catálogos regionales completos (JMA para Japón, CSN para Chile, GeoNet para NZ) para sismos < M2,5 fuera de EE. UU.
2. Objetivo M6,0+ (≈3 veces más positivos) para ganar potencia.
3. Geometría: el M7,4 de Attu (51,8°N 177,1°E) cae justo al oeste de la caja de `Alaska/Aleutianas` (empieza en 180°); decidir con criterio sismológico si se amplía.
