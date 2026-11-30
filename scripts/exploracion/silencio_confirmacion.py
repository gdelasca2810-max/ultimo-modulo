"""EXPLORATORIO (2026-11-30). Confirmación independiente del silencio sísmico con datos 1990-2014 (USGS M4,0+).

Regla fijada ANTES de mirar los datos nuevos (la misma de silencio.py, con M4,0+ en ambas épocas (como silencio.py)):
  silencio = en la caja destino, sismos M4,0+ sin réplicas en 4 días con p <= 0,05 (Poisson, cola inferior) frente a la tasa del último año,
  solo si se esperaban >= 3. Objetivo: M6,5+ (y M6,0+) sin réplicas en la caja en los 7 días siguientes.
Ejecutar desde la raíz del repo. Descarga y deja caché en data/exploracion/placas/silencio/.
"""
import csv, io, os, sys, time, warnings
from datetime import datetime
import numpy as np, pandas as pd, requests
from scipy.stats import poisson
warnings.filterwarnings("ignore")
sys.path.insert(0, "api")
import features_t3 as f3

SP = "data/exploracion/placas/silencio/"
os.makedirs(SP, exist_ok=True)
DIA = 86400
ZONAS = ["Tonga/Kermadec/NZ", "Chile/Peru (Lima-Valpo)"]
zonas = f3.cargar_zonas()
URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"


def pedir(caja, ini, fin):
    r = requests.get(URL, params={"format": "csv", "starttime": ini.strftime("%Y-%m-%dT%H:%M:%S"), "endtime": fin.strftime("%Y-%m-%dT%H:%M:%S"),
                                  "minmagnitude": 4.0, "eventtype": "earthquake", "orderby": "time-asc", "limit": 20000,
                                  "minlatitude": caja[0], "maxlatitude": caja[1], "minlongitude": caja[2], "maxlongitude": caja[3]}, timeout=180)
    r.raise_for_status()
    filas = list(csv.DictReader(io.StringIO(r.text)))
    if len(filas) >= 20000 and (fin - ini).total_seconds() > 3600:
        medio = ini + (fin - ini) / 2
        return pedir(caja, ini, medio) + pedir(caja, medio, fin)
    return filas


def cajas_usgs(a1, a2, o1, o2):
    """Rectángulos de consulta para la caja destino ampliada 3°, partidos en el antimeridiano si hace falta (o2 puede ser > 180)."""
    a1, a2, o1, o2 = max(a1 - 3, -90), min(a2 + 3, 90), o1 - 3, o2 + 3
    if o2 <= 180:
        return [(a1, a2, max(o1, -180), o2)]
    return [(a1, a2, o1, 180), (a1, a2, -180, o2 - 360)]


def catalogo(z):
    a1, a2, o1, o2 = zonas[z]["dest"]
    ruta = SP + "m40_" + z.replace("/", "_").replace(" ", "_").replace("(", "").replace(")", "") + ".csv"
    if not os.path.exists(ruta):
        filas = []
        for caja in cajas_usgs(a1, a2, o1, o2):
            for anio in range(1988, 2015):
                for intento in range(3):
                    try:
                        filas += pedir(caja, datetime(anio, 1, 1), datetime(anio + 1, 1, 1)); break
                    except Exception as e:
                        time.sleep(5)
        pd.DataFrame(filas)[["id", "time", "latitude", "longitude", "depth", "mag"]].to_csv(ruta, index=False)
    h = pd.read_csv(ruta)
    n = pd.read_csv("data/raw/usgs_catalogo_m25_2015_2026.csv")
    n = n[(n.type == "earthquake") & (n.mag >= 4.0)].rename(columns={"time_utc": "time", "depth_km": "depth"})
    n = n[f3.inbox(n.latitude.to_numpy(), n.longitude.to_numpy(), [a1 - 3, a2 + 3, o1 - 3, o2 + 3])]   # solo la caja ampliada
    e = pd.concat([h, n[["id", "time", "latitude", "longitude", "depth", "mag"]]]).drop_duplicates("id", keep="last")
    e["t"] = pd.to_datetime(e["time"], utc=True)
    return e.dropna(subset=["latitude", "longitude", "mag"]).sort_values("t").reset_index(drop=True)


def analizar(z, e, ini, fin, etiqueta):
    ts = e.t.map(lambda x: int(x.timestamp())).to_numpy(np.int64)
    lat, lon, mag = e.latitude.to_numpy(), e.longitude.to_numpy(), e["mag"].to_numpy()
    aft = f3.decluster_gk(ts, lat, lon, mag)
    dest = f3.inbox(lat, lon, zonas[z]["dest"])
    sel = ts[dest & ~aft]
    dias = np.arange(int(pd.Timestamp(ini, tz="UTC").timestamp()), int(pd.Timestamp(fin, tz="UTC").timestamp()), DIA, dtype=np.int64)
    n4 = f3.contar(sel, dias - 4 * DIA, dias); n365 = f3.contar(sel, dias - 369 * DIA, dias - 4 * DIA)
    lam = n365 / 365 * 4
    p = poisson.cdf(n4, np.clip(lam, 1e-9, None))
    sil = (lam >= 3) & (p <= 0.05)
    medible = lam >= 3
    base = dest & ~aft
    res = {}
    for nom, um in (("M6,5+", 6.5), ("M6,0+", 6.0)):
        y = f3.contar(ts[base & (mag >= um)], dias, dias + 7 * DIA) > 0
        mes = pd.Series(pd.to_datetime(dias, unit="s", utc=True)).dt.strftime("%Y-%m").to_numpy()
        # esperado = tasa de la zona entre los días MEDIBLES (misma población que el grupo en silencio)
        t_base = y[medible].mean()
        meses = np.unique(mes)
        rng = np.random.default_rng(1)
        ym = np.array([y[sil & (mes == m)].sum() for m in meses], float); nm = np.array([(sil & (mes == m)).sum() for m in meses], float)
        ymm = np.array([y[medible & ~sil & (mes == m)].sum() for m in meses], float); nmm = np.array([(medible & ~sil & (mes == m)).sum() for m in meses], float)
        def razon(idx):
            a, b = ym[idx].sum(), nm[idx].sum(); c, d = ymm[idx].sum(), nmm[idx].sum()
            return (a / b) / (c / d) if b > 0 and d > 0 and c > 0 else np.nan
        obs = razon(np.arange(len(meses)))
        bs = np.array([razon(rng.integers(0, len(meses), len(meses))) for _ in range(3000)])
        res[nom] = (int(sil.sum()), int(y[sil].sum()), float(y[sil].mean()) if sil.sum() else np.nan, float(y[medible & ~sil].mean()), obs, np.nanpercentile(bs, 2.5), np.nanpercentile(bs, 97.5))
    return int(medible.sum()), res


tot = {}
for z in ZONAS:
    e = catalogo(z)
    print(f"\n=== {z}: {len(e)} eventos M4,0+ ({e.t.min():%Y} - {e.t.max():%Y}) ===")
    for etiqueta, ini, fin in (("INDEPENDIENTE 1990-2014", "1991-01-01", "2015-01-01"), ("YA VISTO 2016-2026 (M4,0+)", "2016-01-05", "2026-10-23")):
        nmed, res = analizar(z, e, ini, fin, etiqueta)
        print(f"-- {etiqueta}: días medibles (>=3 esperados en 4 d) = {nmed}")
        for nom, (n_sil, pos, p_sil, p_nor, razon, lo, hi) in res.items():
            print(f"   {nom}: días en silencio {n_sil:4d} (con evento posterior {pos:3d}) -> P={p_sil * 100:5.1f}% frente a {p_nor * 100:5.1f}% en el resto medible; razón {razon:5.2f}  IC95 [{lo:.2f}, {hi:.2f}]")
