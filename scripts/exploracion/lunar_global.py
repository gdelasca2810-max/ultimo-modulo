"""EXPLORATORIO (2026-11-30). No forma parte de producción. Ver docs/exploracion_patrones_2026-11-30.md.
Ejecutar desde la raíz del repo. Datos auxiliares en data/exploracion/ (no versionado).
"""
import sys, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, "api")
import features_t3 as f3

raw = pd.read_csv("data/raw/usgs_catalogo_m25_2015_2026.csv")
raw["t"] = pd.to_datetime(raw["time_utc"], utc=True)
raw = raw[(raw.type == "earthquake") & (raw.mag >= 5.0) & raw.latitude.notna() & raw.longitude.notna()]
raw = raw.drop_duplicates("id", keep="last").sort_values("t").reset_index(drop=True)
ts = raw.t.map(lambda x: int(x.timestamp())).to_numpy(np.int64)
lat, lon, mag = raw.latitude.to_numpy(), raw.longitude.to_numpy(), raw.mag.to_numpy()

df = pd.read_csv("data/candidate/zona_dia_t3_reconstruido.csv", usecols=["zona", "t_eval_utc", "y_M65_7d"])
df["t"] = pd.to_datetime(df.t_eval_utc, utc=True)
df["s"] = df.t.map(lambda x: int(x.timestamp())).astype(np.int64)
zonas = f3.cargar_zonas()
filas = []
for zona, g in df.groupby("zona"):
    clat, clon = f3.centroide(zonas[zona]["dest"])
    d = f3.distancia_km(clat, clon, lat, lon)
    ev = g.s.to_numpy()
    def n(mask): return f3.contar(ts[mask], ev - f3.W96, ev)
    g = g.copy()
    g["lejos_M5"] = n(d > 3000)                    # M5+ a más de 3000 km de la zona (resto del mundo)
    g["antipoda_M5"] = n(d >= 17000)               # M5+ a >=17000 km: región opuesta del planeta (~3000 km del antípoda)
    g["lejos_M65"] = n((d > 3000) & (mag >= 6.5))  # megaeventos lejanos (disparo dinámico remoto)
    filas.append(g)
D = pd.concat(filas, ignore_index=True)

# fase lunar (0 = nueva, 0.5 = llena); luna nueva de referencia 2000-01-06 18:14 UTC
SIN = 29.530588853 * 86400
ref = int(pd.Timestamp("2000-01-06 18:14", tz="UTC").timestamp())
D["fase"] = ((D.s - ref) % SIN) / SIN
dist_sizigia = np.minimum.reduce([D.fase, (D.fase - 0.5).abs(), 1 - D.fase]) * 29.53  # días a la luna nueva o llena más cercana
D["sizigia2d"] = dist_sizigia <= 2.0
D["bin_fase"] = np.floor(D.fase * 8).astype(int)

D["esperado"] = D.groupby("zona").y_M65_7d.transform("mean")
D["mes"] = D.t.dt.strftime("%Y-%m")
meses = D.mes.unique()
print(f"{len(D)} filas zona-día, {int(D.y_M65_7d.sum())} con M6,5+ en 7 días, {D.zona.nunique()} zonas, {len(meses)} meses")

def razon(sub):
    return sub.y_M65_7d.sum() / sub.esperado.sum() if sub.esperado.sum() > 0 else np.nan

def tabla(col, etiquetas):
    rng = np.random.default_rng(0)
    porm = {m: g for m, g in D.groupby("mes")}
    boots = []
    for _ in range(1500):
        elegidos = rng.choice(meses, len(meses))
        S = pd.concat([porm[m] for m in elegidos])
        boots.append({k: razon(S[S[col] == k]) for k in etiquetas})
    filas = []
    for k in etiquetas:
        sub = D[D[col] == k]
        b = np.array([x[k] for x in boots])
        filas.append((str(k), len(sub), int(sub.y_M65_7d.sum()), razon(sub), np.nanpercentile(b, 2.5), np.nanpercentile(b, 97.5)))
    print(f"{'grupo':16s} {'filas':>7s} {'positivos':>9s} {'observado/esperado':>19s}   IC95 (bloques por mes)")
    for k, n, p, r, lo, hi in filas:
        marca = "  <-- IC no incluye 1" if (lo > 1 or hi < 1) else ""
        print(f"{k:16s} {n:7d} {p:9d} {r:19.2f}   [{lo:.2f}, {hi:.2f}]{marca}")

print("\n=== 1) Fase lunar (8 tramos del ciclo; 0 = luna nueva, 4 = luna llena) ===")
tabla("bin_fase", list(range(8)))
print("\n=== 2) Sizigia (a <=2 días de luna nueva o llena: mareas máximas) ===")
tabla("sizigia2d", [True, False])
for nombre, col in (("M5+ en el resto del mundo (>3000 km), 96 h", "lejos_M5"), ("M5+ en la región opuesta del planeta (>=17000 km), 96 h", "antipoda_M5")):
    D["q"] = pd.qcut(D[col], 4, duplicates="drop", labels=False)
    q = D.groupby("q")[col].agg(["min", "max"])
    print(f"\n=== {nombre}: cuartiles (rango de sismos) ===")
    print(q.to_string())
    tabla("q", sorted(D.q.dropna().unique()))
D["lejos_big"] = D.lejos_M65 >= 1
print("\n=== 3) M6,5+ en otra parte del mundo (>3000 km) en las 96 h previas ===")
tabla("lejos_big", [True, False])
