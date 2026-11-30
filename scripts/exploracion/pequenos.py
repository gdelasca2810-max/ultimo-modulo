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
raw = pd.read_csv("data/raw/usgs_catalogo_m25_2015_2026.csv")
raw["t"] = pd.to_datetime(raw["time_utc"], utc=True)
raw = raw[(raw.type == "earthquake") & raw.latitude.notna() & raw.longitude.notna() & raw.mag.notna()].drop_duplicates("id", keep="last").sort_values("t").reset_index(drop=True)
ts = raw.t.map(lambda x: int(x.timestamp())).to_numpy(np.int64)
lat, lon, mag = raw.latitude.to_numpy(), raw.longitude.to_numpy(), raw.mag.to_numpy()
zonas = f3.cargar_zonas()
P = pd.read_pickle(SP + "D_placas.pkl")[["zona", "t", "s", "y_M65_7d", "mes", "im", "esperado"]]
ZS = ["Alaska/Aleutianas", "Costa O EEUU", "Antillas/Caribe"]
partes = []
for z in ZS:
    g = P[P.zona == z].copy(); ev = g.s.to_numpy()
    inb = f3.inbox(lat, lon, zonas[z]["dest"])
    peq = ts[inb & (mag >= 2.5) & (mag < 4.0)]
    gra = ts[inb & (mag >= 4.0)]
    n4 = f3.contar(peq, ev - 4 * DIA, ev); n30 = f3.contar(peq, ev - 34 * DIA, ev - 4 * DIA); n365 = f3.contar(peq, ev - 369 * DIA, ev - 4 * DIA)
    lam = n365 / 365 * 4
    g["peq_96h"] = n4
    g["peq_ratio"] = np.log(((n4 + .5) / 4) / ((n30 + .5) / 30))
    g["peq_silencio"] = np.where(lam >= 3, -np.log10(np.clip(poisson.cdf(n4, np.clip(lam, 1e-9, None)), 1e-6, 1)), 0.0)
    # proxy de valor b: proporción de M4+ entre todos los sismos M2,5+ en los últimos 30 días (menor = más pequeños relativos), frente al último año
    g4_30 = f3.contar(gra, ev - 34 * DIA, ev); g4_365 = f3.contar(gra, ev - 369 * DIA, ev - 4 * DIA)
    g["frac_grandes_30d"] = np.log((g4_30 + .5) / (n30 + g4_30 + 1)) - np.log((g4_365 + .5) / (n365 + g4_365 + 1))
    g["n_peq_30d"] = n30
    partes.append(g)
D = pd.concat(partes, ignore_index=True)
print(D.groupby("zona").agg(filas=("y_M65_7d", "size"), positivos=("y_M65_7d", "sum"), peq_mediana_96h=("peq_96h", "median")).to_string())
meses = np.array(sorted(D.mes.unique())); im = {m: i for i, m in enumerate(meses)}; D["im"] = D.mes.map(im)
rng = np.random.default_rng(3); BI = rng.integers(0, len(meses), size=(3000, len(meses)))
def ev_(mask):
    ym = np.bincount(D.im[mask], weights=D.y_M65_7d[mask], minlength=len(meses)); em = np.bincount(D.im[mask], weights=D.esperado[mask], minlength=len(meses))
    if em.sum() <= 0: return None
    b = ym[BI].sum(1) / np.where(em[BI].sum(1) > 0, em[BI].sum(1), np.nan)
    return int(mask.sum()), int(ym.sum()), ym.sum() / em.sum(), np.nanpercentile(b, 2.5), np.nanpercentile(b, 97.5)
print("\nObservado/esperado (esperado = tasa de la zona; positivos = días con M6,5+ en 7 d). IC95 por bloques de mes")
for c in ["peq_96h", "peq_ratio", "peq_silencio", "frac_grandes_30d"]:
    q75 = D.groupby("zona")[c].transform(lambda s: s.quantile(.75)); q25 = D.groupby("zona")[c].transform(lambda s: s.quantile(.25))
    for nom, mask in (("ALTO >p75", (D[c] > q75).to_numpy()), ("BAJO <p25", ((D[c] < q25)).to_numpy())):
        r = ev_(mask)
        if r and r[0] > 100 and c != "peq_silencio" or (r and c == "peq_silencio" and nom == "ALTO >p75" and r[0] > 100):
            print(f"{c:18s} {nom:10s} filas={r[0]:6d} pos={r[1]:4d} obs/esp={r[2]:.2f} IC95=[{r[3]:.2f}, {r[4]:.2f}]{'  <--' if (r[3] > 1 or r[4] < 1) else ''}")
