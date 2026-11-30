"""EXPLORATORIO (2026-11-30). No forma parte de producción. Ver docs/exploracion_patrones_2026-11-30.md.
Ejecutar desde la raíz del repo. Datos auxiliares en data/exploracion/ (no versionado).
"""
import csv, io, os, time
from datetime import datetime
import requests

SP = "data/exploracion/placas/california/"
os.makedirs(SP, exist_ok=True)
URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
CAJA = (28, 53, -132, -111)  # caja destino de Costa O EEUU ampliada 4 grados


def pedir(ini, fin, minmag):
    r = requests.get(URL, params={"format": "csv", "starttime": ini.strftime("%Y-%m-%dT%H:%M:%S"), "endtime": fin.strftime("%Y-%m-%dT%H:%M:%S"),
                                  "minmagnitude": minmag, "eventtype": "earthquake", "orderby": "time-asc", "limit": 20000,
                                  "minlatitude": CAJA[0], "maxlatitude": CAJA[1], "minlongitude": CAJA[2], "maxlongitude": CAJA[3]}, timeout=180)
    r.raise_for_status()
    filas = list(csv.DictReader(io.StringIO(r.text)))
    if len(filas) >= 20000 and (fin - ini).total_seconds() > 3600:
        medio = ini + (fin - ini) / 2
        return pedir(ini, medio, minmag) + pedir(medio, fin, minmag)
    return filas


for anio in range(2000, 2027):
    ruta = SP + f"{anio}.csv"
    if os.path.exists(ruta):
        continue
    fin = datetime(anio + 1, 1, 1) if anio < 2026 else datetime(2026, 10, 24)
    for intento in range(4):
        try:
            filas = pedir(datetime(anio, 1, 1), fin, 1.0)
            break
        except Exception as e:
            print("reintento", anio, type(e).__name__, flush=True); time.sleep(10)
    else:
        print("FALLO", anio, flush=True); continue
    with open(ruta, "w", newline="", encoding="utf8") as f:
        w = csv.writer(f); w.writerow(["id", "time", "latitude", "longitude", "depth", "mag"])
        for x in filas:
            w.writerow([x["id"], x["time"], x["latitude"], x["longitude"], x["depth"], x["mag"]])
    print(anio, len(filas), flush=True)
print("LISTO", flush=True)
