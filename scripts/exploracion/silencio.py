"""EXPLORATORIO (2026-11-30). No forma parte de producción. Ver docs/exploracion_patrones_2026-11-30.md.
Ejecutar desde la raíz del repo. Datos auxiliares en data/exploracion/ (no versionado).
"""
import sys, warnings
import numpy as np, pandas as pd
from scipy.stats import poisson
warnings.filterwarnings("ignore")
sys.path.insert(0, "api")
import features_t3 as f3

raw = pd.read_csv("data/raw/usgs_catalogo_m25_2015_2026.csv")
raw["t"] = pd.to_datetime(raw["time_utc"], utc=True)
raw = raw[(raw.type == "earthquake") & (raw.mag >= 4.0) & raw.latitude.notna() & raw.longitude.notna() & raw.depth_km.notna()]
raw = raw.drop_duplicates("id", keep="last").sort_values("t").reset_index(drop=True)
ts = raw.t.map(lambda x: int(x.timestamp())).to_numpy(np.int64)
lat, lon, dep, mag = raw.latitude.to_numpy(), raw.longitude.to_numpy(), raw.depth_km.to_numpy(), raw.mag.to_numpy()
aft = f3.decluster_gk(ts, lat, lon, mag)
zonas = f3.cargar_zonas()
DIA = 86400

def feats(zona, ev):
    m = f3.mascaras_zona(zonas[zona], lat, lon, dep, mag, aft)
    sel = ts[m["dest"] & ~aft]                       # caja destino, M4+, cualquier profundidad, sin réplicas
    n4 = f3.contar(sel, ev - 4 * DIA, ev)
    n30 = f3.contar(sel, ev - 34 * DIA, ev - 4 * DIA)  # los 30 días ANTERIORES a esos 4 (ventanas sin solapar)
    n365 = f3.contar(sel, ev - 369 * DIA, ev - 4 * DIA)
    i = np.searchsorted(sel, ev, side="left") - 1
    ult = np.where(i >= 0, sel[np.clip(i, 0, None)], ev - 3650 * DIA)
    return n4, n30, n365, (ev - ult) / DIA

df = pd.read_csv("data/candidate/zona_dia_t3_reconstruido.csv", usecols=["zona", "t_eval_utc", "y_M65_7d"])
df["t"] = pd.to_datetime(df.t_eval_utc, utc=True)
df["s"] = df.t.map(lambda x: int(x.timestamp())).astype(np.int64)
partes = []
for zona, g in df.groupby("zona"):
    n4, n30, n365, ds = feats(zona, g.s.to_numpy())
    g = g.copy()
    g["n4"], g["n30"], g["n365"], g["dias_sin"] = n4, n30, n365, ds
    partes.append(g)
D = pd.concat(partes, ignore_index=True)
D["ratio"] = ((D.n4 + 0.5) / 4) / ((D.n30 + 0.5) / 30)                      # tasa de 4 días / tasa de los 30 días previos
lam = D.n365 / 365 * 4                                                       # sismos esperados en 4 días según el último año
D["p_silencio"] = poisson.cdf(D.n4, lam.clip(lower=1e-9))
D["medible"] = lam >= 3                                                      # solo se puede hablar de «silencio» si se esperaban >=3
D["esp_dias"] = 365 / D.n365.clip(lower=1)                                   # intervalo típico entre sismos (días)
D["silencio_rel"] = D.dias_sin / D.esp_dias                                  # días sin sismos / intervalo típico

D["esperado"] = D.groupby("zona").y_M65_7d.transform("mean")
D["mes"] = D.t.dt.strftime("%Y-%m")
def razon(s): return s.y_M65_7d.sum() / s.esperado.sum() if s.esperado.sum() > 0 else np.nan
def tabla(sub_df, col, etiquetas, titulo):
    print("\n" + titulo)
    rng = np.random.default_rng(1)
    pm = {m: g for m, g in sub_df.groupby('mes')}
    meses = np.array(list(pm))
    boots = []
    for _ in range(1000):
        S = pd.concat([pm[m] for m in rng.choice(meses, len(meses))])
        boots.append({k: razon(S[S[col] == k]) for k in etiquetas})
    print(f"{'grupo':26s} {'filas':>7s} {'pos.':>5s} {'obs/esp':>8s}   IC95")
    for k in etiquetas:
        s = sub_df[sub_df[col] == k]; b = np.array([x[k] for x in boots])
        lo, hi = np.nanpercentile(b, 2.5), np.nanpercentile(b, 97.5)
        print(f"{str(k):26s} {len(s):7d} {int(s.y_M65_7d.sum()):5d} {razon(s):8.2f}   [{lo:.2f}, {hi:.2f}]{'  <--' if (lo > 1 or hi < 1) else ''}")

print(f"{len(D)} zona-días; {int(D.y_M65_7d.sum())} con M6,5+ en 7 días; medibles para silencio: {int(D.medible.sum())}")
etq = ["silencio (<0,25)", "algo bajo (0,25–0,75)", "normal (0,75–1,5)", "alza (1,5–3)", "ráfaga (>3)"]
D["g_ratio"] = pd.cut(D.ratio, [0, .25, .75, 1.5, 3, 1e9], labels=etq, right=False).astype(str)
tabla(D, "g_ratio", etq, "=== 1) Tasa de 4 días / tasa de los 30 días previos (caja destino, M4+, sin réplicas) ===")
M = D[D.medible].copy()
M["g_sil"] = np.where(M.p_silencio <= 0.01, "silencio fuerte (p<=0,01)", np.where(M.p_silencio <= 0.05, "silencio (p<=0,05)", "normal (p>0,05)"))
tabla(M, "g_sil", ["silencio fuerte (p<=0,01)", "silencio (p<=0,05)", "normal (p>0,05)"],
      "=== 2) Silencio atípico: sismos en 4 días MENOS de lo esperado por el último año (Poisson), solo zonas-días con >=3 esperados ===")
M["g_dias"] = pd.cut(M.silencio_rel, [-1, 0.5, 1, 2, 4, 1e9], labels=["<0,5x", "0,5–1x", "1–2x", "2–4x", ">4x"], right=False).astype(str)
tabla(M, "g_dias", ["<0,5x", "0,5–1x", "1–2x", "2–4x", ">4x"], "=== 3) Días sin ningún sismo, en múltiplos del intervalo típico entre sismos de esa zona ===")


print("=== Comprobación del silencio (p<=0,05): dos mitades y episodios independientes ===")
S = M[M.p_silencio <= 0.05].sort_values(["zona", "s"])
for nombre, sub in (("2016–2020", M[M.t < "2021-01-01"]), ("2021–2026", M[M.t >= "2021-01-01"])):
    sub = sub.copy(); sub["g"] = np.where(sub.p_silencio <= 0.05, "silencio", "normal")
    tabla(sub, "g", ["silencio", "normal"], f"-- {nombre}")
ep = 0; epos = 0
for z_, g in S.groupby("zona"):
    ultimo = -10**12; hubo = False
    for _, r in g.iterrows():
        if r.s - ultimo > 7 * DIA:
            ep += 1
        ultimo = r.s
        # episodio positivo si algún día del episodio tuvo y=1 (aprox.)
    epos += int(g.y_M65_7d.sum() > 0)
print(f"Zona-días en silencio: {len(S)}; episodios separados >7 días: {ep}; zonas con algún positivo: {epos} de {S.zona.nunique()}")
print("Positivos por zona (silencio p<=0,05):", S.groupby("zona").y_M65_7d.sum().to_dict())

# Los 15 M6,5+ de Kamchatka: un día antes
print("\n=== Kamchatka/Kuriles: un día antes de cada M6,5+ ===")
z = "Kamchatka/Kuriles"; m = f3.mascaras_zona(zonas[z], lat, lon, dep, mag, aft)
idx = np.where(m["dest"] & ~aft & (mag >= 6.5))[0]; ev = ts[idx] - DIA
n4, n30, n365, ds = feats(z, ev)
lam = n365 / 365 * 4
for k, e in enumerate(idx):
    rt = ((n4[k] + .5) / 4) / ((n30[k] + .5) / 30)
    print(f"{raw.t[e]:%Y-%m-%d} M{mag[e]:.1f}  n4={n4[k]:2d} n30={n30[k]:3d}  esperado4d={lam[k]:.1f}  ratio={rt:.2f}  p_silencio={poisson.cdf(n4[k], max(lam[k],1e-9)):.2f}  dias_sin_sismo={ds[k]:.1f}")
