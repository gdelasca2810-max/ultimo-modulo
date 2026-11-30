"""EXPLORATORIO (2026-11-30). No forma parte de producción. Ver docs/exploracion_patrones_2026-11-30.md.
Ejecutar desde la raíz del repo. Datos auxiliares en data/exploracion/ (no versionado).
"""
import sys, warnings
import numpy as np, pandas as pd
from scipy.stats import poisson
warnings.filterwarnings("ignore")
sys.path.insert(0, "api")
import features_t3 as f3

SP = "data/exploracion/placas/"
DIA = 86400
CAJAS = {"Alaska/Aleutianas": (46, 66, -184, -141), "Costa O EEUU": (28, 53, -132, -111), "Antillas/Caribe": (6, 24, -72, -54)}
zonas = f3.cargar_zonas()
actual = pd.read_csv("data/raw/usgs_catalogo_m25_2015_2026.csv")
actual = actual[(actual.type == "earthquake") & actual.mag.notna()].rename(columns={"time_utc": "time", "depth_km": "depth"})

cat, filas = {}, []
for z, (a1, a2, o1, o2) in CAJAS.items():
    h = pd.read_csv(SP + "hist_" + z.replace("/", "_").replace(" ", "_") + ".csv")
    n = actual[(actual.latitude >= a1) & (actual.latitude <= a2) & (actual.longitude >= o1) & (actual.longitude <= o2)][["id", "time", "latitude", "longitude", "depth", "mag"]]
    e = pd.concat([h, n]).drop_duplicates("id", keep="last")
    e["t"] = pd.to_datetime(e["time"], utc=True)
    e = e.dropna(subset=["latitude", "longitude", "mag"]).sort_values("t").reset_index(drop=True)
    e["depth"] = e.depth.fillna(10.0)
    cat[z] = e
    pq = e[(e.mag < 4.0)].groupby(e.t.dt.year).size()
    print(f"{z:20s} {len(e)} eventos; M2,5-3,9 por año:", {int(k): int(v) for k, v in pq.items() if k in (1992, 1996, 2000, 2004, 2008, 2012, 2016, 2020, 2024)})

SIN, SIN_FIN = int(pd.Timestamp("1992-01-01", tz="UTC").timestamp()), int(pd.Timestamp("2026-10-23", tz="UTC").timestamp())
dias = np.arange(SIN, SIN_FIN, DIA, dtype=np.int64)
partes, eventos_fuertes = [], []
VENT = {"4d": 4, "7d": 7, "14d": 14, "30d": 30}
for z, e in cat.items():
    ts = e.t.map(lambda x: int(x.timestamp())).to_numpy(np.int64)
    lat, lon, dep, mag = e.latitude.to_numpy(), e.longitude.to_numpy(), e.depth.to_numpy(), e["mag"].to_numpy()
    grande = mag >= 4.0
    aft = np.zeros(len(e), bool)
    aft[grande] = f3.decluster_gk(ts[grande], lat[grande], lon[grande], mag[grande])
    dest = f3.inbox(lat, lon, zonas[z]["dest"])
    clat, clon = f3.centroide(zonas[z]["dest"])
    d = f3.distancia_km(clat, clon, lat, lon)
    base = dest & ~aft
    y65 = f3.contar(ts[base & (mag >= 6.5)], dias, dias + 7 * DIA) > 0
    y60 = f3.contar(ts[base & (mag >= 6.0)], dias, dias + 7 * DIA) > 0
    g = pd.DataFrame({"zona": z, "s": dias, "y65": y65, "y60": y60})
    g["t"] = pd.to_datetime(g.s, unit="s", utc=True)
    pequeno = (mag >= 2.5) & (mag < 4.0)
    sub = {"caja": dest, "d<=100km": d <= 100, "d100-300": (d > 100) & (d <= 300), "d300-500": (d > 300) & (d <= 500),
           "prof<20": dest & (dep < 20), "prof20-70": dest & (dep >= 20) & (dep < 70), "prof>=70": dest & (dep >= 70)}
    for nom, m in sub.items():
        serie = ts[pequeno & m]
        n365 = f3.contar(serie, dias - 400 * DIA, dias - 35 * DIA)  # normal: ~un año, SIN solapar con las ventanas (hasta 30 d)
        tasa = n365 / 365.0
        for vn, v in VENT.items():
            n = f3.contar(serie, dias - v * DIA, dias)
            lam = tasa * v
            g[f"{nom}|{vn}"] = np.where(lam >= 2, poisson.sf(n - 1, np.clip(lam, 1e-9, None)), 1.0)  # P(>= n | normal); pequeño = exceso
            if nom == "caja":
                g[f"cnt|{vn}"] = n; g[f"lam|{vn}"] = lam
    g["M5_30d"] = f3.contar(ts[dest & (mag >= 5.0)], dias - 30 * DIA, dias) > 0   # hubo un M5+ en la caja en los últimos 30 d
    partes.append(g)
    for i in np.where(base & (mag >= 6.5))[0]:
        t_ev = ts[i]
        ev = np.array([t_ev - DIA])
        fila = {"zona": z, "fecha": e.t[i].strftime("%Y-%m-%d"), "M": mag[i], "prof": round(dep[i])}
        for vn in ("4d", "7d", "30d"):
            v = VENT[vn]; serie = ts[pequeno & dest]
            n = int(f3.contar(serie, ev - v * DIA, ev)[0]); lam = float(f3.contar(serie, ev - 400 * DIA, ev - 35 * DIA)[0] / 365 * v)
            fila[f"peq_{vn}"] = n; fila[f"norm_{vn}"] = round(lam, 1)
        fila["M5+ previo 30d"] = bool(f3.contar(ts[dest & (mag >= 5.0)], ev - 30 * DIA, ev)[0] > 0)
        eventos_fuertes.append(fila)
D = pd.concat(partes, ignore_index=True)
D["mes"] = D.t.dt.strftime("%Y-%m")
meses = np.array(sorted(D.mes.unique())); D["im"] = D.mes.map({m: i for i, m in enumerate(meses)})
for y in ("y65", "y60"):
    D["esp_" + y] = D.groupby("zona")[y].transform("mean")
print(f"\n{len(D)} zona-días (3 zonas, 1992-2026); días con M6,5+ en 7 d: {int(D.y65.sum())}; con M6,0+: {int(D.y60.sum())}")
rng = np.random.default_rng(5); BI = rng.integers(0, len(meses), size=(2000, len(meses)))

def razon(mask, y):
    ym = np.bincount(D.im[mask], weights=D[y][mask].astype(float), minlength=len(meses))
    em = np.bincount(D.im[mask], weights=D["esp_" + y][mask], minlength=len(meses))
    if em.sum() <= 0: return None
    b = ym[BI].sum(1) / np.where(em[BI].sum(1) > 0, em[BI].sum(1), np.nan)
    return int(mask.sum()), int(ym.sum()), ym.sum() / em.sum(), np.nanpercentile(b, 2.5), np.nanpercentile(b, 97.5), np.nanpercentile(b, 0.1), np.nanpercentile(b, 99.9)

print("\n=== EXCESO de sismos pequeños (M2,5–3,9) respecto al último año de la zona (Poisson, p<=0,01) -> riesgo de M6,5+ / M6,0+ en 7 días ===")
print("IC95 y, entre corchetes, IC99,8 (corrige ~56 contrastes). 'sin M5+ previo' = excluye los días con un M5+ en la caja en los 30 días anteriores")
print(f"{'característica':16s} {'obj':4s} {'filas':>6s} {'pos':>4s} {'obs/esp':>8s} {'IC95':>14s} {'IC99,8':>14s} | {'filas':>6s} {'pos':>4s} {'obs/esp':>8s} {'IC95':>14s}  (sin M5+ previo)")
sig = []
for nom in ["caja", "d<=100km", "d100-300", "d300-500", "prof<20", "prof20-70", "prof>=70"]:
    for vn in VENT:
        for y in ("y65", "y60"):
            mk = (D[f"{nom}|{vn}"] <= 0.01).to_numpy()
            r = razon(mk, y)
            r2 = razon(mk & ~D.M5_30d.to_numpy(), y)
            if r and r[0] >= 80:
                m1 = "<--" if (r[3] > 1) else ""
                s2 = f"{r2[0]:6d} {r2[1]:4d} {r2[2]:8.2f} [{r2[3]:.2f},{r2[4]:.2f}]" if r2 and r2[0] >= 80 else "   (pocos días)"
                print(f"{nom + '|' + vn:16s} {y[1:]:4s} {r[0]:6d} {r[1]:4d} {r[2]:8.2f} [{r[3]:.2f},{r[4]:.2f}] [{r[5]:.2f},{r[6]:.2f}] | {s2} {m1}")
                if r[3] > 1: sig.append((nom, vn, y, r[2], r[3], r[4], r[5]))
print("\nContrastes con límite inferior del IC95 > 1:", len(sig))
for s in sig: print("  ", s)

F = pd.DataFrame(eventos_fuertes).sort_values("fecha")
print(f"\n=== Los {len(F)} sismos M6,5+ (sin réplicas) de las 3 zonas, 1992–2026: sismos pequeños en la caja el día antes (n = observados, norm = lo normal en esa ventana) ===")
print(F.to_string(index=False))
ex4 = ((F.peq_4d > F.norm_4d * 2) & (F.peq_4d >= 3)).sum(); ex7 = ((F.peq_7d > F.norm_7d * 2) & (F.peq_7d >= 3)).sum()
print(f"\nCon más del doble de lo normal (y >=3) en 4 d: {ex4}/{len(F)}; en 7 d: {ex7}/{len(F)}")
# y, para comparar: qué fracción de TODOS los días cumple esa condición
c4 = ((D["cnt|4d"] > 2 * D["lam|4d"]) & (D["cnt|4d"] >= 3) & (D["lam|4d"] >= 0.1)).mean(); c7 = ((D["cnt|7d"] > 2 * D["lam|7d"]) & (D["cnt|7d"] >= 3) & (D["lam|7d"] >= 0.1)).mean()
print(f"Fracción de TODOS los días (control) que cumplen el mismo criterio: 4 d {c4 * 100:.1f}%  7 d {c7 * 100:.1f}%")
