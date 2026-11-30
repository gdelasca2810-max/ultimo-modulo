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
import criterios_despliegue as cd

SP = "data/exploracion/placas/"
DIA = 86400
TARGET = "y_M65_7d"
t0 = time.time()

# ---------------- catálogo y features sísmicas ----------------
raw = pd.read_csv("data/raw/usgs_catalogo_m25_2015_2026.csv")
raw["t"] = pd.to_datetime(raw["time_utc"], utc=True)
raw = raw[(raw.type == "earthquake") & (raw.mag >= 4.0) & raw.latitude.notna() & raw.longitude.notna() & raw.depth_km.notna()]
raw = raw.drop_duplicates("id", keep="last").sort_values("t").reset_index(drop=True)
ts = raw.t.map(lambda x: int(x.timestamp())).to_numpy(np.int64)
lat, lon, dep, mag = raw.latitude.to_numpy(), raw.longitude.to_numpy(), raw.depth_km.to_numpy(), raw.mag.to_numpy()
aft = f3.decluster_gk(ts, lat, lon, mag)
zonas = f3.cargar_zonas()
big = mag >= 5.0

P = pd.read_pickle(SP + "D_placas.pkl")          # zona, t, s, target, 9 celdas de placas vecinas + TOTAL
parts = []
for zona, g in P.groupby("zona"):
    ev = g.s.to_numpy()
    m = f3.mascaras_zona(zonas[zona], lat, lon, dep, mag, aft)
    g = g.copy()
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
    d5 = f3.distancia_km(clat, clon, lat[big], lon[big])
    t5, mg5 = ts[big], mag[big]
    g["lejos_M5"] = f3.contar(t5[d5 > 3000], ev - f3.W96, ev)
    g["antipoda_M5"] = f3.contar(t5[d5 >= 17000], ev - f3.W96, ev)
    g["lejos_M65"] = (f3.contar(t5[(d5 > 3000) & (mg5 >= 6.5)], ev - f3.W96, ev) > 0).astype(float)
    parts.append(g)
D = pd.concat(parts, ignore_index=True)
print(f"features sísmicas listas ({time.time() - t0:.0f}s): {len(D)} filas")

# ---------------- astronomía (Meeus, baja precisión) ----------------
def astro(sec):
    jd = sec / 86400.0 + 2440587.5
    T = (jd - 2451545.0) / 36525.0
    r = np.radians
    D_ = r((297.8501921 + 445267.1114034 * T) % 360)
    M = r((357.5291092 + 35999.0502909 * T) % 360)        # anomalía solar
    Mp = r((134.9633964 + 477198.8675055 * T) % 360)      # anomalía lunar
    F = r((93.2720950 + 483202.0175233 * T) % 360)
    terminos = [(0, 0, 1, 0, -20905355), (2, 0, -1, 0, -3699111), (2, 0, 0, 0, -2955968), (0, 0, 2, 0, -569925), (0, 1, 0, 0, 48888),
                (0, 0, 0, 2, -3149), (2, 0, -2, 0, 246158), (2, -1, -1, 0, -152138), (2, 0, 1, 0, -170733), (2, -1, 0, 0, -204586),
                (0, 1, -1, 0, -129620), (1, 0, 0, 0, 108743), (0, 1, 1, 0, 104755), (2, 0, 0, -2, 10321), (0, 0, 1, -2, 79661)]
    dm = 385000.56 + sum(c * np.cos(a * D_ + b * M + cc * Mp + d * F) for a, b, cc, d, c in terminos) / 1000.0
    R = 1.00014 - 0.01671 * np.cos(M) - 0.00014 * np.cos(2 * M)
    Tm = (384400.0 / dm) ** 3
    Ts = 0.46 * (1.0 / R) ** 3
    return dm, R, Tm + Ts * np.cos(2 * D_), np.cos(2 * D_), np.cos(D_), np.sin(D_)

# comprobación: perigeo de la «superluna» del 17-oct-2024 (~357 000 km)
chk = np.array([int(pd.Timestamp("2024-10-17 12:00", tz="UTC").timestamp())])
print("distancia Luna 2024-10-17 12:00 UTC (esperado ~357 000 km):", round(float(astro(chk)[0][0])))
dm, R, marea, c2, c1, s1 = astro(D.s.to_numpy().astype(float))
D["luna_dist"] = (dm - 384400) / 10000.0
D["luna_perigeo"] = (dm < 365000).astype(float)
D["sol_dist"] = (R - 1.0) / 0.0167
D["marea"] = (marea - marea.mean()) / marea.std()
D["sizigia_cos2"], D["fase_cos"], D["fase_sin"] = c2, c1, s1

# ---------------- grupos de variables ----------------
PLAC = [c for c in D.columns if "|" in c] + ["TOTAL"]
for c in PLAC + ["loc300_con", "loc300_sin", "loc500_con", "prof70", "lejos_M5", "antipoda_M5"]:
    D["L_" + c] = np.log1p(D[c])
G = {
    "S sísmicas locales (actual)": ["L_loc300_con", "L_loc300_sin", "L_loc500_con", "L_prof70"],
    "Q silencio y tasa 4d/30d": ["silencio", "lograt"],
    "P placas vecinas (7 d)": ["L_" + c for c in PLAC],
    "W resto del mundo/antípoda": ["L_lejos_M5", "L_antipoda_M5", "lejos_M65"],
    "A astronomía (Luna, Sol, marea, fase)": ["luna_dist", "luna_perigeo", "sol_dist", "marea", "sizigia_cos2", "fase_cos", "fase_sin"],
}
MODELOS = {
    "S": ["S"], "S+Q": ["S", "Q"], "S+P": ["S", "P"], "S+W": ["S", "W"], "S+A": ["S", "A"],
    "SOLO nuevas (Q+P+W+A)": ["Q", "P", "W", "A"],
    "TODO combinado (S+Q+P+W+A)": ["S", "Q", "P", "W", "A"],
}
def cols_de(claves):
    return sum([G[[k for k in G if k.startswith(c + " ")][0]] for c in claves], [])

# ---------------- modelo logístico con offset (tasa de la zona) ----------------
def tasas(df):
    return df.groupby("zona")[TARGET].mean().clip(lower=1e-4)

class Logit:
    def __init__(self, lam): self.lam = lam
    def fit(self, X, y, off):
        self.mu, self.sd = X.mean(0), X.std(0) + 1e-9
        Z = (X - self.mu) / self.sd
        def f(th):
            w, b = th[:-1], th[-1]
            p = expit(off + b + Z @ w)
            ll = np.sum(y * np.log(p + 1e-12) + (1 - y) * np.log(1 - p + 1e-12))
            g = p - y
            return -ll + 0.5 * self.lam * np.sum(w ** 2), np.concatenate([Z.T @ g + self.lam * w, [g.sum()]])
        r = minimize(f, np.zeros(Z.shape[1] + 1), jac=True, method="L-BFGS-B")
        self.w, self.b = r.x[:-1], r.x[-1]
        return self
    def predict(self, X, off): return expit(off + self.b + ((X - self.mu) / self.sd) @ self.w)

def ajustar_predecir(fit, test, cols, lam):
    pr = tasas(fit)
    m = Logit(lam).fit(fit[cols].to_numpy(float), fit[TARGET].to_numpy(float), logit(fit.zona.map(pr).to_numpy(float)))
    pb = test.zona.map(pr).to_numpy(float)
    return m, m.predict(test[cols].to_numpy(float), logit(pb)), pb

def logloss(y, p): return float(-np.mean(y * np.log(p + 1e-12) + (1 - y) * np.log(1 - p + 1e-12)))

dev = D[D.t <= pd.Timestamp("2023-12-31 23:59:59", tz="UTC")]
LAMS = [10, 100, 1000, 10000]
def cv_lambda(cols):
    res = {}
    for lam in LAMS:
        yy, pp = [], []
        for anio in range(2016, 2024):
            ini, fin = pd.Timestamp(f"{anio}-01-01", tz="UTC"), pd.Timestamp(f"{anio}-12-31 23:59:59", tz="UTC")
            fuera = dev[(dev.t >= ini) & (dev.t <= fin)]
            dentro = dev[(dev.t < ini - pd.Timedelta(days=7)) | (dev.t > fin + pd.Timedelta(days=7))]
            _, p, _ = ajustar_predecir(dentro, fuera, cols, lam)
            yy.append(fuera[TARGET].to_numpy()); pp.append(p)
        res[lam] = logloss(np.concatenate(yy), np.concatenate(pp))
    return res

fit = D[D.t <= pd.Timestamp("2023-12-24 23:59:59", tz="UTC")]
test = D[D.t >= pd.Timestamp("2024-01-08", tz="UTC")]
y = test[TARGET].to_numpy(float)
bloq = test.t.dt.strftime("%Y-%m").to_numpy()
pr_fit = tasas(fit)
p_base = test.zona.map(pr_fit).to_numpy(float)
mb = cd.metricas(y, p_base)
print(f"\nTEST 2024-01-08+: {len(test)} filas, {int(y.sum())} positivos. Baseline (tasa de zona): AUC {mb['auc']:.4f} AP {mb['ap']:.4f} Brier {mb['brier']:.5f}")
ll_cv_base = None
resultados = {}
for nombre, claves in MODELOS.items():
    cols = cols_de(claves)
    cv = cv_lambda(cols)
    lam = min(cv, key=cv.get)
    m, p, _ = ajustar_predecir(fit, test, cols, lam)
    resultados[nombre] = (cols, lam, cv[lam], m, p)
    print(f"  {nombre:30s} lambda={lam:<6d} CV logloss={cv[lam]:.5f}  ({len(cols)} variables)")
# CV del baseline (sin variables) para referencia
yy, pp = [], []
for anio in range(2016, 2024):
    ini, fin = pd.Timestamp(f"{anio}-01-01", tz="UTC"), pd.Timestamp(f"{anio}-12-31 23:59:59", tz="UTC")
    fuera = dev[(dev.t >= ini) & (dev.t <= fin)]; dentro = dev[(dev.t < ini - pd.Timedelta(days=7)) | (dev.t > fin + pd.Timedelta(days=7))]
    yy.append(fuera[TARGET].to_numpy()); pp.append(fuera.zona.map(tasas(dentro)).to_numpy(float))
ll_base = logloss(np.concatenate(yy), np.concatenate(pp))
print(f"  {'baseline (sin variables)':30s} CV logloss={ll_base:.5f}")

print("\n=== TEST fuera de muestra (modelo ajustado con datos <= 2023, evaluado 2024+) ===")
print(f"{'modelo':30s} {'AUC':>7s} {'AP':>7s} {'Brier x1e5 vs base':>19s} | vs base: dAUC [IC95]            dAP [IC95]    | vs S: dAUC [IC95]")
pS = resultados["S"][4]
for nombre, (cols, lam, cvl, m, p) in resultados.items():
    mt = cd.metricas(y, p)
    ic = cd.bootstrap_bloques(y, p, p_base, bloq, n_boot=400)
    s_txt = ""
    if nombre != "S":
        ics = cd.bootstrap_bloques(y, p, pS, bloq, n_boot=400)
        s_txt = f"{mt['auc'] - cd.metricas(y, pS)['auc']:+.3f} [{ics['auc'][0]:+.3f},{ics['auc'][1]:+.3f}]"
    print(f"{nombre:30s} {mt['auc']:7.4f} {mt['ap']:7.4f} {(mt['brier'] - mb['brier']) * 1e5:+19.2f} | "
          f"{mt['auc'] - mb['auc']:+.3f} [{ic['auc'][0]:+.3f},{ic['auc'][1]:+.3f}]  {mt['ap'] - mb['ap']:+.3f} [{ic['ap'][0]:+.3f},{ic['ap'][1]:+.3f}] | {s_txt}")

# pesos del modelo combinado (estandarizados)
cols, lam, _, m, p = resultados["TODO combinado (S+Q+P+W+A)"]
w = pd.Series(m.w, index=cols).sort_values(key=abs, ascending=False)
print("\nMayores pesos del modelo combinado (variables estandarizadas; >0 sube el riesgo):")
print(w.head(12).round(3).to_string())
print("\nPesos de las variables astronómicas en el modelo combinado:")
print(w[[c for c in cols if c in G["A astronomía (Luna, Sol, marea, fase)"]]].round(3).to_string())

# ---------------- no lineal: árboles con todo (techo exploratorio, usa la tasa de zona como entrada) ----------------
from sklearn.ensemble import HistGradientBoostingClassifier
todas = cols_de(["S", "Q", "P", "W", "A"])
Xf = fit[todas].assign(prior=logit(fit.zona.map(pr_fit).to_numpy(float))).to_numpy(float)
Xt = test[todas].assign(prior=logit(p_base)).to_numpy(float)
h = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=150, min_samples_leaf=300, l2_regularization=10, random_state=0)
h.fit(Xf, fit[TARGET].to_numpy(int))
ph = h.predict_proba(Xt)[:, 1]
mh = cd.metricas(y, ph); ich = cd.bootstrap_bloques(y, ph, p_base, bloq, n_boot=400)
print(f"\nÁrboles (todas las variables + tasa de zona): AUC {mh['auc']:.4f} AP {mh['ap']:.4f} Brier {(mh['brier'] - mb['brier']) * 1e5:+.2f}e-5 | vs base dAUC {mh['auc'] - mb['auc']:+.3f} [{ich['auc'][0]:+.3f},{ich['auc'][1]:+.3f}] dAP {mh['ap'] - mb['ap']:+.3f} [{ich['ap'][0]:+.3f},{ich['ap'][1]:+.3f}]")
print(f"\ntiempo total {time.time() - t0:.0f}s")
