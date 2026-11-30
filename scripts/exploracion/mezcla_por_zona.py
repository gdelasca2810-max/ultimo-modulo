"""EXPLORATORIO (2026-11-30). No forma parte de producción. Ver docs/exploracion_patrones_2026-11-30.md.
Ejecutar desde la raíz del repo. Datos auxiliares en data/exploracion/ (no versionado).
"""
import sys, warnings, time
import numpy as np, pandas as pd
from scipy.optimize import minimize
from scipy.special import expit, logit
from scipy.stats import poisson
warnings.filterwarnings("ignore")
sys.path.insert(0, "api")
import features_t3 as f3

SP = "data/exploracion/placas/"
DIA = 86400
TARGET = "y_M65_7d"
t0 = time.time()

# ---------- features (mismas definiciones que la prueba combinada) ----------
raw = pd.read_csv("data/raw/usgs_catalogo_m25_2015_2026.csv")
raw["t"] = pd.to_datetime(raw["time_utc"], utc=True)
raw = raw[(raw.type == "earthquake") & (raw.mag >= 4.0) & raw.latitude.notna() & raw.longitude.notna() & raw.depth_km.notna()]
raw = raw.drop_duplicates("id", keep="last").sort_values("t").reset_index(drop=True)
ts = raw.t.map(lambda x: int(x.timestamp())).to_numpy(np.int64)
lat, lon, dep, mag = raw.latitude.to_numpy(), raw.longitude.to_numpy(), raw.depth_km.to_numpy(), raw.mag.to_numpy()
aft = f3.decluster_gk(ts, lat, lon, mag)
zonas = f3.cargar_zonas()
big = mag >= 5.0
P = pd.read_pickle(SP + "D_placas.pkl")
parts = []
for zona, g in P.groupby("zona"):
    g = g.sort_values("s").copy()
    ev = g.s.to_numpy()
    m = f3.mascaras_zona(zonas[zona], lat, lon, dep, mag, aft)
    g["loc300_con"] = f3.contar(ts[m["local"]], ev - f3.W96, ev)
    g["loc300_sin"] = f3.contar(ts[m["local_sin"]], ev - f3.W96, ev)
    g["loc500_con"] = f3.contar(ts[m["regional"]], ev - f3.W96, ev)
    g["prof70"] = f3.contar(ts[m["prof70"]], ev - f3.W96, ev)
    sel = ts[m["dest"] & ~aft]
    n4 = f3.contar(sel, ev - 4 * DIA, ev); n30 = f3.contar(sel, ev - 34 * DIA, ev - 4 * DIA); n365 = f3.contar(sel, ev - 369 * DIA, ev - 4 * DIA)
    lam = n365 / 365 * 4
    g["silencio"] = np.where(lam >= 3, -np.log10(np.clip(poisson.cdf(n4, np.clip(lam, 1e-9, None)), 1e-6, 1)), 0.0)
    g["lograt"] = np.log(((n4 + .5) / 4) / ((n30 + .5) / 30))
    clat, clon = f3.centroide(zonas[zona]["dest"])
    d5 = f3.distancia_km(clat, clon, lat[big], lon[big]); t5, mg5 = ts[big], mag[big]
    g["lejos_M65"] = (f3.contar(t5[(d5 > 3000) & (mg5 >= 6.5)], ev - f3.W96, ev) > 0).astype(float)
    g["antipoda_M5"] = f3.contar(t5[d5 >= 17000], ev - f3.W96, ev)
    parts.append(g)
D = pd.concat(parts, ignore_index=True)

def astro(sec):
    jd = sec / 86400.0 + 2440587.5; T = (jd - 2451545.0) / 36525.0; r = np.radians
    D_ = r((297.8501921 + 445267.1114034 * T) % 360); M = r((357.5291092 + 35999.0502909 * T) % 360)
    Mp = r((134.9633964 + 477198.8675055 * T) % 360); F = r((93.2720950 + 483202.0175233 * T) % 360)
    tr = [(0, 0, 1, 0, -20905355), (2, 0, -1, 0, -3699111), (2, 0, 0, 0, -2955968), (0, 0, 2, 0, -569925), (0, 1, 0, 0, 48888),
          (0, 0, 0, 2, -3149), (2, 0, -2, 0, 246158), (2, -1, -1, 0, -152138), (2, 0, 1, 0, -170733), (2, -1, 0, 0, -204586),
          (0, 1, -1, 0, -129620), (1, 0, 0, 0, 108743), (0, 1, 1, 0, 104755), (2, 0, 0, -2, 10321), (0, 0, 1, -2, 79661)]
    dm = 385000.56 + sum(c * np.cos(a * D_ + b * M + cc * Mp + d * F) for a, b, cc, d, c in tr) / 1000.0
    return dm, np.cos(2 * D_)
dm, c2 = astro(D.s.to_numpy().astype(float))
D["luna_perigeo"] = (dm < 365000).astype(float); D["sizigia_cos2"] = c2
for c in ("loc300_con", "loc300_sin", "loc500_con", "prof70", "antipoda_M5", "TOTAL", "M6,0+ | intermedio 40-150"):
    D["L_" + c] = np.log1p(D[c])
D = D.sort_values(["zona", "s"]).reset_index(drop=True)
D["anio"] = D.t.dt.year
D["mes"] = D.t.dt.strftime("%Y-%m")

S = ["L_loc300_con", "L_loc300_sin", "L_loc500_con", "L_prof70"]
MEJOR = {  # la pista más fuerte de cada familia probada
    "Q silencio": ["silencio", "lograt"],
    "P placas": ["L_TOTAL", "L_M6,0+ | intermedio 40-150"],
    "W mundo": ["lejos_M65", "L_antipoda_M5"],
    "A astro": ["sizigia_cos2", "luna_perigeo"],
}
TODAS = sum(MEJOR.values(), [])
VARIANTES = {"S": S, "S+Q": S + MEJOR["Q silencio"], "S+mejor-de-todas": S + TODAS}

class Logit:
    def __init__(self, lam): self.lam = lam
    def fit(self, X, y, off):
        self.mu, self.sd = X.mean(0), X.std(0) + 1e-9
        Z = (X - self.mu) / self.sd
        def f(th):
            w, b = th[:-1], th[-1]; p = expit(off + b + Z @ w)
            g = p - y
            return -np.sum(y * np.log(p + 1e-12) + (1 - y) * np.log(1 - p + 1e-12)) + 0.5 * self.lam * np.sum(w ** 2), np.concatenate([Z.T @ g + self.lam * w, [g.sum()]])
        r = minimize(f, np.zeros(Z.shape[1] + 1), jac=True, method="L-BFGS-B", options={"maxiter": 80})
        self.w, self.b = r.x[:-1], r.x[-1]; return self
    def predict(self, X, off): return expit(off + self.b + ((X - self.mu) / self.sd) @ self.w)

ANIOS = list(range(2016, 2027))
ZON = sorted(D.zona.unique())
datos = {z: D[D.zona == z].reset_index(drop=True) for z in ZON}

def cv_zona(gz, cols, lam):
    """Validación cruzada dejando un año fuera; devuelve predicción fuera de muestra para cada fila de la zona."""
    y = gz[TARGET].to_numpy(float); X = gz[cols].to_numpy(float); t = gz.t
    pred = np.full(len(gz), np.nan)
    for a in ANIOS:
        ini, fin = pd.Timestamp(f"{a}-01-01", tz="UTC"), pd.Timestamp(f"{a}-12-31 23:59:59", tz="UTC")
        fuera = ((t >= ini) & (t <= fin)).to_numpy()
        dentro = ((t < ini - pd.Timedelta(days=7)) | (t > fin + pd.Timedelta(days=7))).to_numpy()
        if fuera.sum() == 0 or dentro.sum() < 200:
            continue
        pr = float(np.clip(y[dentro].mean(), 1e-4, 0.5)); off = logit(pr)
        m = Logit(lam).fit(X[dentro], y[dentro], np.full(dentro.sum(), off))
        pred[fuera] = m.predict(X[fuera], np.full(fuera.sum(), off))
    return pred

def ll(y, p): return -(y * np.log(p + 1e-12) + (1 - y) * np.log(1 - p + 1e-12))

def evaluar(lam, desplazar=None, variantes=("S", "S+Q", "S+mejor-de-todas")):
    """Devuelve {zona: {variante: vector de pérdida por fila}}. `desplazar` = {zona: lag} desplaza en el tiempo las variables NO sísmicas locales."""
    out = {}
    for z in ZON:
        gz = datos[z].copy()
        if desplazar is not None:
            lag = desplazar[z]
            for c in TODAS:
                gz[c] = np.roll(gz[c].to_numpy(), lag)   # rompe la alineación con el objetivo, conserva la autocorrelación
        y = gz[TARGET].to_numpy(float); res = {}
        for v in variantes:
            p = cv_zona(gz, VARIANTES[v], lam); ok = ~np.isnan(p)
            res[v] = (ll(y[ok], p[ok]), ok)
        out[z] = res
    return out

# ---------- elegir lambda (global, igual para todas las zonas) ----------
print(f"features listas ({time.time() - t0:.0f}s): {len(D)} filas, {len(ZON)} zonas")
tot = {}
for lam in (30, 300, 3000):
    r = evaluar(lam, variantes=("S", "S+mejor-de-todas"))
    tot[lam] = sum((r[z]["S"][0].sum() - r[z]["S+mejor-de-todas"][0].sum()) for z in ZON)
    print(f"  lambda={lam:5d}: mejora total de log-verosimilitud de (S+mejor-de-todas) sobre S = {tot[lam] * 1e0:+.2f}  ({time.time() - t0:.0f}s)", flush=True)
LAM = max(tot, key=tot.get)
print("lambda elegido (el más favorable a la mezcla, a propósito):", LAM)

obs = evaluar(LAM)
filas = []
rng = np.random.default_rng(2)
NPERM = 24
perm = []
for k in range(NPERM):
    lags = {z: int(rng.integers(120, len(datos[z]) - 120)) for z in ZON}
    perm.append(evaluar(LAM, desplazar=lags, variantes=("S", "S+Q", "S+mejor-de-todas")))
    if k % 6 == 5: print(f"  permutación {k + 1}/{NPERM} ({time.time() - t0:.0f}s)", flush=True)

def delta(res, z, v):  # mejora de log-verosimilitud total frente a S (positivo = mejor)
    return float(res[z]["S"][0].sum() - res[z][v][0].sum())

print("\n=== Por zona: mejora de la verosimilitud al añadir variables a las sísmicas locales (S), validación dejando un año fuera ===")
print("Δ>0 = mejora. 'p' = fracción de %d desplazamientos temporales aleatorios (mismos datos, sin alineación real) con una mejora igual o mayor en esa zona\n" % NPERM)
print(f"{'zona':26s} {'pos':>4s} | {'Δ S+Q':>7s} {'p':>5s} | {'Δ S+mejor':>9s} {'p':>5s}")
tabla = []
for z in ZON:
    pos = int(datos[z][TARGET].sum())
    r = []
    for v in ("S+Q", "S+mejor-de-todas"):
        d0 = delta(obs, z, v); nulo = np.array([delta(p, z, v) for p in perm])
        r += [d0, (np.sum(nulo >= d0) + 1) / (NPERM + 1)]
    tabla.append((z, pos, *r))
    print(f"{z:26s} {pos:4d} | {r[0]:+7.2f} {r[1]:5.2f} | {r[2]:+9.2f} {r[3]:5.2f}")
T = pd.DataFrame(tabla, columns=["zona", "pos", "dQ", "pQ", "dM", "pM"])
for col_d, col_p, nom in (("dQ", "pQ", "S+Q"), ("dM", "pM", "S+mejor-de-todas")):
    nulo_n = [sum(delta(p, z, "S+Q" if nom == "S+Q" else "S+mejor-de-todas") > 0 for z in ZON) for p in perm]
    nulo_max = [max(delta(p, z, "S+Q" if nom == "S+Q" else "S+mejor-de-todas") for z in ZON) for p in perm]
    n_obs = int((T[col_d] > 0).sum()); max_obs = float(T[col_d].max())
    print(f"\n{nom}: zonas con mejora = {n_obs}/20 (con alineación al azar: media {np.mean(nulo_n):.1f}, rango {min(nulo_n)}-{max(nulo_n)}); "
          f"mejor zona = {max_obs:+.2f} (azar: media del máximo {np.mean(nulo_max):+.2f}, máximo visto {max(nulo_max):+.2f}; p(máximo) = {(np.sum(np.array(nulo_max) >= max_obs) + 1) / (NPERM + 1):.2f})")
print(f"\ntiempo total {time.time() - t0:.0f}s")
