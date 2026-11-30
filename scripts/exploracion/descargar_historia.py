"""EXPLORATORIO (2026-11-30). No forma parte de producción. Ver docs/exploracion_patrones_2026-11-30.md.
Ejecutar desde la raíz del repo. Datos auxiliares en data/exploracion/ (no versionado).
"""
import csv, io, sys, time
from datetime import datetime, timedelta
import requests
import pandas as pd

SP = "data/exploracion/placas/"
URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
CAJAS = {  # caja destino ampliada 4° (radio de hasta ~500 km alrededor del centroide)
    "Alaska/Aleutianas": (46, 66, -184, -141),
    "Costa O EEUU": (28, 53, -132, -111),
    "Antillas/Caribe": (6, 24, -72, -54),
}


def pedir(caja, ini, fin):
    r = requests.get(URL, params={"format": "csv", "starttime": ini.strftime("%Y-%m-%d"), "endtime": fin.strftime("%Y-%m-%d"),
                                  "minmagnitude": 2.5, "eventtype": "earthquake", "orderby": "time-asc", "limit": 20000,
                                  "minlatitude": caja[0], "maxlatitude": caja[1], "minlongitude": caja[2], "maxlongitude": caja[3]}, timeout=120)
    r.raise_for_status()
    filas = list(csv.DictReader(io.StringIO(r.text)))
    if len(filas) >= 20000 and (fin - ini).days > 1:  # tope de la API: dividir
        medio = ini + (fin - ini) / 2
        return pedir(caja, ini, medio) + pedir(caja, medio, fin)
    return filas


for zona, caja in CAJAS.items():
    todas = []
    for anio in range(1990, 2015):
        for intento in range(3):
            try:
                todas += pedir(caja, datetime(anio, 1, 1), datetime(anio + 1, 1, 1))
                break
            except Exception as e:
                print("reintento", zona, anio, type(e).__name__, flush=True); time.sleep(5)
    df = pd.DataFrame(todas)[["id", "time", "latitude", "longitude", "depth", "mag"]]
    df.to_csv(SP + "hist_" + zona.replace("/", "_").replace(" ", "_") + ".csv", index=False)
    print(zona, len(df), "eventos 1990-2014", flush=True)
