"""EXPLORATORIO (2026-11-30). No forma parte de producción. Ver docs/exploracion_patrones_2026-11-30.md.
Ejecutar desde la raíz del repo. Datos auxiliares en data/exploracion/ (no versionado).
"""
import json, sys, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, "api")
import features_t3 as f3

SP = "data/exploracion/placas/"
DIA = 86400

# ---------------- placas PB2002 ----------------
g = json.load(open(SP + "PB2002_plates.json"))
placas = {}
for f in g["features"]:
    c = f["geometry"]["coordinates"]
    anillos = [c[0]] if f["geometry"]["type"] == "Polygon" else [p[0] for p in c]
    placas.setdefault(f["properties"]["Code"], []).extend(np.array(a, float) for a in anillos)
NOMBRES = {f["properties"]["Code"]: f["properties"]["PlateName"] for f in g["features"]}


def dentro(lon, lat, anillo):
    x1, y1 = anillo[:-1, 0], anillo[:-1, 1]
    x2, y2 = anillo[1:, 0], anillo[1:, 1]
    r = np.zeros(len(lon), bool)
    cand = (lon >= anillo[:, 0].min()) & (lon <= anillo[:, 0].max()) & (lat >= anillo[:, 1].min()) & (lat <= anillo[:, 1].max())
    ii = np.where(cand)[0]
    px, py = lon[ii], lat[ii]
    par = np.zeros(len(ii), bool)
    for a, b, c_, d in zip(x1, y1, x2, y2):
        if b == d:
            continue
        cruza = ((b > py) != (d > py))
        xint = a + (py - b) * (c_ - a) / (d - b)
        par ^= cruza & (px < xint)
    r[ii] = par
    return r


def asignar(lon, lat):
    out = np.full(len(lon), "", dtype=object)
    for cod, anillos in placas.items():
        libre = out == ""
        for an in anillos:
            m = dentro(lon, lat, an) & libre
            out[m] = cod
    return out


# adyacencia por vértices compartidos
verts = {c: {(round(x, 2), round(y, 2)) for a in an for x, y in a} for c, an in placas.items()}
vecinas = {c: {o for o in verts if o != c and len(verts[c] & verts[o]) >= 2} for c in verts}

# ---------------- catálogo ----------------
raw = pd.read_csv("data/raw/usgs_catalogo_m25_2015_2026.csv")
raw["t"] = pd.to_datetime(raw["time_utc"], utc=True)
raw = raw[(raw.type == "earthquake") & (raw.mag >= 4.0) & raw.latitude.notna() & raw.longitude.notna() & raw.depth_km.notna()]
raw = raw.drop_duplicates("id", keep="last").sort_values("t").reset_index(drop=True)
ts = raw.t.map(lambda x: int(x.timestamp())).to_numpy(np.int64)
lat, lon, dep, mag = raw.latitude.to_numpy(), raw.longitude.to_numpy(), raw.depth_km.to_numpy(), raw.mag.to_numpy()
plc = asignar(lon, lat)
print(f"{len(raw)} sismos M4+; sin placa asignada: {(plc == '').sum()}")

zonas = f3.cargar_zonas()
# placas «propias» de cada zona: las que cubren >=10 % de una malla dentro de su caja de destino
propias, vec = {}, {}
for z, d in zonas.items():
    a1, a2, o1, o2 = d["dest"]
    glat, glon = np.meshgrid(np.linspace(a1, a2, 25), np.linspace(o1, o2, 25))
    glon = np.where(glon > 180, glon - 360, glon)
    pz = asignar(glon.ravel(), glat.ravel())
    cnt = pd.Series(pz[pz != ""]).value_counts(normalize=True)
    propias[z] = set(cnt[cnt >= 0.10].index)
    vec[z] = set().union(*[vecinas[p] for p in propias[z]]) - propias[z] if propias[z] else set()
    print(f"{z:26s} placas propias {sorted(propias[z])} | vecinas {sorted(vec[z])}")

# ---------------- zona-días y características ----------------
df = pd.read_csv("data/candidate/zona_dia_t3_reconstruido.csv", usecols=["zona", "t_eval_utc", "y_M65_7d"])
df["t"] = pd.to_datetime(df.t_eval_utc, utc=True)
df["s"] = df.t.map(lambda x: int(x.timestamp())).astype(np.int64)

MAGS = {"M4,0-4,9": (4.0, 5.0), "M5,0-5,9": (5.0, 6.0), "M6,0+": (6.0, 99)}
PROFS = {"somero <40 km": (0, 40), "intermedio 40-150": (40, 150), "profundo >150": (150, 1000)}
RMIN, RMAX = 500, 3000   # fuera del radio local (que ya usa el modelo) y sin irse al otro lado del mundo
partes = []
for zona, gz in df.groupby("zona"):
    clat, clon = f3.centroide(zonas[zona]["dest"])
    d = f3.distancia_km(clat, clon, lat, lon)
    base = np.isin(plc, list(vec[zona])) & (d > RMIN) & (d <= RMAX)
    ev = gz.s.to_numpy()
    gz = gz.copy()
    for mn, (m1, m2) in MAGS.items():
        for pn, (p1, p2) in PROFS.items():
            msk = base & (mag >= m1) & (mag < m2) & (dep >= p1) & (dep < p2)
            gz[f"{mn} | {pn}"] = f3.contar(ts[msk], ev - 7 * DIA, ev)
    gz["TOTAL"] = f3.contar(ts[base], ev - 7 * DIA, ev)
    partes.append(gz)
D = pd.concat(partes, ignore_index=True)
D["esperado"] = D.groupby("zona").y_M65_7d.transform("mean")
D["mes"] = D.t.dt.strftime("%Y-%m")
meses = np.array(sorted(D.mes.unique()))
idx_mes = {m: i for i, m in enumerate(meses)}
D["im"] = D.mes.map(idx_mes)
print(f"\n{len(D)} zona-días, {int(D.y_M65_7d.sum())} con M6,5+ en 7 días. Ventana: 7 días previos; sismos en placas vecinas a {RMIN}-{RMAX} km de la zona.")

rng = np.random.default_rng(7)
NB = 3000
boot_idx = rng.integers(0, len(meses), size=(NB, len(meses)))


def evaluar(mask):
    ym = np.bincount(D.im[mask], weights=D.y_M65_7d[mask], minlength=len(meses))
    em = np.bincount(D.im[mask], weights=D.esperado[mask], minlength=len(meses))
    obs, esp = ym.sum(), em.sum()
    if esp <= 0:
        return None
    b = ym[boot_idx].sum(1) / np.where(em[boot_idx].sum(1) > 0, em[boot_idx].sum(1), np.nan)
    return int(mask.sum()), int(obs), obs / esp, np.nanpercentile(b, 0.1), np.nanpercentile(b, 99.9), np.nanpercentile(b, 2.5), np.nanpercentile(b, 97.5)


cols = [c for c in D.columns if "|" in c] + ["TOTAL"]
filas = []
for c in cols:
    q75 = D.groupby("zona")[c].transform(lambda s: s.quantile(0.75))
    q25 = D.groupby("zona")[c].transform(lambda s: s.quantile(0.25))
    for nombre, mask in (("ALTO (> p75 de la zona)", (D[c] > q75).to_numpy()), ("BAJO (< p25 de la zona)", ((D[c] < q25) & (q25 > 0)).to_numpy())):
        r = evaluar(mask)
        if r and r[0] >= 300:
            filas.append((c, nombre) + r)
R = pd.DataFrame(filas, columns=["característica", "grupo", "filas", "positivos", "obs/esp", "lo99.9", "hi99.9", "lo95", "hi95"])
print("\n(Con %d contrastes, se usa IC de 99,9 %% para compensar comparaciones múltiples; el IC95 se muestra como referencia)" % len(R))
pd.set_option("display.width", 250)
print(R.round(2).to_string(index=False))
print("\nSignificativos con IC95 que excluye 1:", R[(R.lo95 > 1) | (R.hi95 < 1)][["característica", "grupo", "obs/esp", "lo95", "hi95"]].round(2).to_string(index=False))
print("Significativos con IC99,9 que excluye 1:", int(((R["lo99.9"] > 1) | (R["hi99.9"] < 1)).sum()))
D.to_pickle(SP + "D_placas.pkl")
