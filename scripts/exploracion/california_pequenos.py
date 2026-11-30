"""EXPLORATORIO (2026-11-30). No forma parte de producción. Ver docs/exploracion_patrones_2026-11-30.md.
Ejecutar desde la raíz del repo. Datos auxiliares en data/exploracion/ (no versionado).
"""
import glob, sys, warnings
import numpy as np, pandas as pd
from scipy.stats import poisson
warnings.filterwarnings("ignore")
sys.path.insert(0, "api")
import features_t3 as f3

SP = "data/exploracion/placas/california/"
DIA = 86400
Z = "Costa O EEUU"
zona = f3.cargar_zonas()[Z]
e = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(SP + "*.csv"))]).drop_duplicates("id")
e["t"] = pd.to_datetime(e.time, utc=True)
e = e.dropna(subset=["latitude", "longitude", "mag"]).sort_values("t").reset_index(drop=True)
e["depth"] = e.depth.fillna(8.0)
ts = e.t.map(lambda x: int(x.timestamp())).to_numpy(np.int64)
lat, lon, dep, mag = e.latitude.to_numpy(), e.longitude.to_numpy(), e.depth.to_numpy(), e["mag"].to_numpy()
print(f"{len(e)} eventos M>={mag.min():.1f}; por año M1,0–1,4 / M1,5–1,9 / M2,0–2,4 / M2,5–3,9:")
for a in (2001, 2005, 2010, 2015, 2020, 2025):
    s = e.t.dt.year.to_numpy() == a
    print(" ", a, [int(((mag >= lo) & (mag < hi) & s).sum()) for lo, hi in ((1.0, 1.5), (1.5, 2.0), (2.0, 2.5), (2.5, 4.0))])

grande = mag >= 4.0
aft = np.zeros(len(e), bool)
aft[grande] = f3.decluster_gk(ts[grande], lat[grande], lon[grande], mag[grande])
dest = f3.inbox(lat, lon, zona["dest"])
clat, clon = f3.centroide(zona["dest"])
d = f3.distancia_km(clat, clon, lat, lon)
base = dest & ~aft
dias = np.arange(int(pd.Timestamp("2001-02-01", tz="UTC").timestamp()), int(pd.Timestamp("2026-10-23", tz="UTC").timestamp()), DIA, dtype=np.int64)
G = pd.DataFrame({"s": dias})
G["t"] = pd.to_datetime(G.s, unit="s", utc=True)
for nm, um in (("65", 6.5), ("60", 6.0), ("55", 5.5)):
    G["y" + nm] = f3.contar(ts[base & (mag >= um)], dias, dias + 7 * DIA) > 0
G["M4_30d"] = f3.contar(ts[dest & (mag >= 5.0)], dias - 30 * DIA, dias) > 0     # hubo un M4+ en la caja en los últimos 30 d (réplicas/secuencias)
print(f"\n{len(G)} días (2001-02 a 2026-10). Días con M5,5+/6,0+/6,5+ en 7 d: {int(G.y55.sum())}/{int(G.y60.sum())}/{int(G.y65.sum())}; días con M5+ previo en 30 d: {G.M4_30d.mean() * 100:.0f}%")

VENT = {"4d": 4, "7d": 7, "14d": 14, "30d": 30}
BANDAS = {"M1,0-1,4": (1.0, 1.5), "M1,5-1,9": (1.5, 2.0), "M2,0-2,4": (2.0, 2.5), "M2,5-3,9": (2.5, 4.0), "M>=1,5": (1.5, 4.0)}
ESPACIO = {"caja": dest, "d<=100km": d <= 100, "d100-300": (d > 100) & (d <= 300), "d300-500": (d > 300) & (d <= 500),
           "prof<5": dest & (dep < 5), "prof5-15": dest & (dep >= 5) & (dep < 15), "prof>=15": dest & (dep >= 15)}
def exceso(serie):
    out = {}
    n365 = f3.contar(serie, dias - 400 * DIA, dias - 35 * DIA); tasa = n365 / 365.0
    for vn, v in VENT.items():
        n = f3.contar(serie, dias - v * DIA, dias); lam = tasa * v
        out[vn] = (np.where(lam >= 2, poisson.sf(n - 1, np.clip(lam, 1e-9, None)), 1.0), n, lam)
    return out
EX = {}
for bn, (lo, hi) in BANDAS.items():
    for sn, sm in ESPACIO.items():
        if sn != "caja" and bn not in ("M>=1,5",):
            continue   # distancia y profundidad solo con M>=1,5 para no multiplicar contrastes
        EX[(bn, sn)] = exceso(ts[(mag >= lo) & (mag < hi) & sm])

G["mes"] = G.t.dt.strftime("%Y-%m"); meses = np.array(sorted(G.mes.unique())); G["im"] = G.mes.map({m: i for i, m in enumerate(meses)})
for y in ("y65", "y60", "y55"):
    G["esp_" + y] = G[y].mean()
rng = np.random.default_rng(11); BI = rng.integers(0, len(meses), size=(3000, len(meses)))
def razon(mask, y):
    ym = np.bincount(G.im[mask], weights=G[y][mask].astype(float), minlength=len(meses)); em = np.bincount(G.im[mask], weights=np.full(int(mask.sum()), G["esp_" + y].iloc[0]), minlength=len(meses)) if False else np.bincount(G.im[mask], minlength=len(meses)) * G["esp_" + y].iloc[0]
    if em.sum() <= 0: return None
    b = ym[BI].sum(1) / np.where(em[BI].sum(1) > 0, em[BI].sum(1), np.nan)
    return int(mask.sum()), int(ym.sum()), ym.sum() / em.sum(), np.nanpercentile(b, 2.5), np.nanpercentile(b, 97.5), np.nanpercentile(b, 0.1), np.nanpercentile(b, 99.9)

sin = ~G.M4_30d.to_numpy()
tot = 0; marcados = []
print("\n=== EXCESO de sismos pequeños (Poisson p<=0,01 frente al último año) -> M5,5+ / M6,0+ / M6,5+ en 7 d. IC95 y [IC99,9] ===")
print(f"{'característica':22s} {'obj':3s} | todos los días: {'filas':>5s} {'pos':>3s} {'obs/esp':>7s} {'IC95':>13s} | sin M5+ previo: {'filas':>5s} {'pos':>3s} {'obs/esp':>7s} {'IC95':>13s}")
for (bn, sn), dd in EX.items():
    for vn in VENT:
        p = dd[vn][0]
        for y in ("y55", "y60", "y65"):
            mk = p <= 0.01
            r = razon(mk, y); r2 = razon(mk & sin, y)
            if r and r[0] >= 60:
                tot += 1
                f2 = f"{r2[0]:5d} {r2[1]:3d} {r2[2]:7.2f} [{r2[3]:.2f},{r2[4]:.2f}]" if r2 and r2[0] >= 60 else "   (pocos días)"
                marca = "  <-- IC95>1" if r[3] > 1 else ""
                marca2 = "  <-- IC95>1 (SIN M5+ previo)" if (r2 and r2[0] >= 60 and r2[3] > 1) else ""
                if r[3] > 1 or (r2 and r2[0] >= 60 and r2[3] > 1): marcados.append((bn, sn, vn, y, r[2], r[3], r2[2] if r2 else None, r2[3] if r2 else None))
                print(f"{bn + '|' + sn + '|' + vn:22s} {y[1:]:3s} | {r[0]:19d} {r[1]:3d} {r[2]:7.2f} [{r[3]:.2f},{r[4]:.2f}] | {f2}{marca}{marca2}")
print(f"\nContrastes hechos: {tot}. Con IC95 > 1 (en alguna de las dos columnas): {len(marcados)}  (por azar se esperan ~{tot * 0.025 * 2:.0f})")
for m in marcados: print("  ", m)

# casos fuertes: el día antes
print("\n=== M6,0+ (sin réplicas) 2001–2026: el día antes. Pequeños observados / normales en la caja (M>=1,5) ===")
idx = np.where(base & (mag >= 6.0) & (ts >= dias[0] + 400 * DIA))[0]
ser = ts[(mag >= 1.5) & (mag < 4.0) & dest]; ser1 = ts[(mag >= 1.0) & (mag < 1.5) & dest]
for i in idx:
    ev = np.array([ts[i] - DIA])
    fila = [f"{e.t[i]:%Y-%m-%d} M{mag[i]:.1f}"]
    for nom, s_ in (("M1,5-3,9", ser), ("M1,0-1,4", ser1)):
        for v in (4, 7):
            n = int(f3.contar(s_, ev - v * DIA, ev)[0]); lam = float(f3.contar(s_, ev - 400 * DIA, ev - 35 * DIA)[0] / 365 * v)
            fila.append(f"{nom} {v}d: {n}/{lam:.0f}")
    fila.append("M5+ previo 30d: " + ("sí" if f3.contar(ts[dest & (mag >= 5.0)], ev - 30 * DIA, ev)[0] > 0 else "no"))
    print("  " + " | ".join(fila))
