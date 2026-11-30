"""EXPLORATORIO (2026-11-30). No forma parte de producción. Ver docs/exploracion_patrones_2026-11-30.md.
Ejecutar desde la raíz del repo. Datos auxiliares en data/exploracion/ (no versionado).
"""
import sys, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, "api")
import features_t3 as f3
import main

raw = pd.read_csv("data/raw/usgs_catalogo_m25_2015_2026.csv")
raw["t"] = pd.to_datetime(raw["time_utc"], utc=True)
raw = raw[(raw.type == "earthquake") & (raw.mag >= 4.0) & raw.latitude.notna() & raw.longitude.notna() & raw.depth_km.notna()]
raw = raw.drop_duplicates("id", keep="last").sort_values("t").reset_index(drop=True)
ts = raw.t.map(lambda x: int(x.timestamp())).to_numpy(np.int64)
lat, lon, dep, mag = raw.latitude.to_numpy(), raw.longitude.to_numpy(), raw.depth_km.to_numpy(), raw.mag.to_numpy()
aft = f3.decluster_gk(ts, lat, lon, mag)
ZN = "Kamchatka/Kuriles"
z = f3.cargar_zonas()[ZN]
m = f3.mascaras_zona(z, lat, lon, dep, mag, aft)
dest_main = m["dest"] & ~aft

def feats(evals):
    out = {}
    for nombre, clave in (("loc300_con", "local"), ("loc300_sin", "local_sin"), ("loc500_con", "regional"), ("prof70", "prof70")):
        out[nombre] = f3.contar(ts[m[clave]], evals - f3.W96, evals)
    # exploratorias (NO son del modelo)
    out["M5mas_500"] = f3.contar(ts[m["regional"] & (mag >= 5.0)], evals - f3.W96, evals)
    out["M5mas_dest"] = f3.contar(ts[m["dest"] & (mag >= 5.0)], evals - f3.W96, evals)
    return out

def mult_alerta(f, i):
    p = main.calcular_prediccion(main.ConsultaRiesgo(zona=ZN, loc200_n96_con=int(f["loc300_con"][i]), loc200_n96_sin45=int(f["loc300_sin"][i]),
            loc500_n96_con=int(f["loc500_con"][i]), lat_n96_prof70_150=int(f["prof70"][i])))
    return p["multiplicador_riesgo"], bool(p["alerta_enjambre"]) and p["multiplicador_riesgo"] >= 2.0

UM = 6.5
ev_idx = np.where(dest_main & (mag >= UM))[0]
ev_ts = ts[ev_idx]
print(f"Sismos M>={UM} (sin réplicas) en {ZN} 2016-2026: {len(ev_idx)}")

# ---- A) un día antes de cada sismo (los 10 más recientes) ----
t_eval = ev_ts - 86400
F = feats(t_eval)
filas = []
for i, e in enumerate(ev_idx):
    mu, al = mult_alerta(F, i)
    filas.append({"fecha": raw.t[e].strftime("%Y-%m-%d"), "M": mag[e], "prof": round(dep[e]), "<=300 con": int(F["loc300_con"][i]),
                  "<=300 sin": int(F["loc300_sin"][i]), "<=500": int(F["loc500_con"][i]), "70-150": int(F["prof70"][i]),
                  "M5+ caja": int(F["M5mas_dest"][i]), "mult": mu, "alerta": "SÍ" if al else "no"})
tabla = pd.DataFrame(filas)
print("\n=== A) Un día antes de cada sismo M6,5+ (ventana de 96 h) — los 10 más recientes ===")
print(tabla.tail(10).to_string(index=False))
print("\nTodos:", len(tabla), "| con alerta:", int((tabla.alerta == "SÍ").sum()), "| con >=1 sismo sin réplicas a <=300 km:", int((tabla["<=300 sin"] >= 1).sum()),
      "| con >=3:", int((tabla["<=300 sin"] >= 3).sum()), "| mult>=1,5:", int((tabla.mult >= 1.5).sum()))

# ---- B) controles: TODOS los días ----
dias = np.arange(int(pd.Timestamp("2016-01-01", tz="UTC").timestamp()), int(pd.Timestamp("2026-10-23", tz="UTC").timestamp()), 86400, dtype=np.int64)
G = feats(dias)
y = f3.contar(ts[dest_main & (mag >= UM)], dias, dias + 7 * 86400) > 0
base = y.mean()
print(f"\n=== B) Controles: {len(dias)} días; en {int(y.sum())} ({base*100:.1f} %) hubo un M{UM}+ en los 7 días siguientes ===")
mus = np.array([mult_alerta(G, i) for i in range(len(dias))], dtype=object)
mult = mus[:, 0].astype(float); alerta = mus[:, 1].astype(bool)
reglas = {
    "alerta del proyecto (>=2x y enjambre)": alerta,
    "multiplicador >= 1,5": mult >= 1.5,
    "sin réplicas <=300 km >= 1": G["loc300_sin"] >= 1,
    "sin réplicas <=300 km >= 3": G["loc300_sin"] >= 3,
    "sin réplicas <=300 km >= 5": G["loc300_sin"] >= 5,
    "total <=500 km >= 5": G["loc500_con"] >= 5,
    "(explor.) M5+ en la caja en 96 h >= 1": G["M5mas_dest"] >= 1,
    "(explor.) M5+ en la caja en 96 h >= 2": G["M5mas_dest"] >= 2,
}
# días «un día antes de un sismo»: y=1 por construcción; recall = fracción de sismos precedidos por la regla
print(f"{'regla':45s} {'días marcados':>13s} {'% de días':>9s} {'P(M6,5+ en 7 d | marcado)':>26s} {'lift':>6s} {'sismos precedidos':>18s}")
mapeo = {"alerta del proyecto (>=2x y enjambre)": lambda i: tabla.alerta.iloc[i] == "SÍ",
         "multiplicador >= 1,5": lambda i: tabla.mult.iloc[i] >= 1.5,
         "sin réplicas <=300 km >= 1": lambda i: F["loc300_sin"][i] >= 1,
         "sin réplicas <=300 km >= 3": lambda i: F["loc300_sin"][i] >= 3,
         "sin réplicas <=300 km >= 5": lambda i: F["loc300_sin"][i] >= 5,
         "total <=500 km >= 5": lambda i: F["loc500_con"][i] >= 5,
         "(explor.) M5+ en la caja en 96 h >= 1": lambda i: F["M5mas_dest"][i] >= 1,
         "(explor.) M5+ en la caja en 96 h >= 2": lambda i: F["M5mas_dest"][i] >= 2}
for nom, mk in reglas.items():
    n = int(mk.sum()); p = float(y[mk].mean()) if n else float("nan")
    cap = sum(bool(mapeo[nom](i)) for i in range(len(ev_idx)))
    print(f"{nom:45s} {n:13d} {n/len(dias)*100:8.1f}% {p*100:25.1f}% {p/base if n else float('nan'):6.1f} {cap:>10d}/{len(ev_idx)}")
