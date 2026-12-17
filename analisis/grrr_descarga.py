"""Descarga del conjunto Google Runoff Reanalysis & Reforecast (GRRR, Google Flood Hub, CC BY 4.0)
para el punto del Paraná en Barranqueras/Corrientes (hybas 6120816240) y puntos vecinos.
Corre en GitHub Actions (acceso anónimo al bucket público gs://flood-forecasting). Deja en analisis/grrr/:
  estructura.txt      qué contiene cada zarr (para revisar)
  puntos.csv          puntos elegidos (id, lat, lon, distancia)
  reanalisis.csv      caudal simulado diario (m³/s) de cada punto
  reforecast_<id>.csv pronósticos pasados por fecha de emisión y anticipación (si existen)"""
import sys, traceback, numpy as np, pandas as pd, xarray as xr, gcsfs
from pathlib import Path
OUT = Path(__file__).resolve().parent / "grrr"; OUT.mkdir(exist_ok=True)
BASE = "flood-forecasting/hydrologic_predictions/model_id_8583a5c2_v0"
fs = gcsfs.GCSFileSystem(token="anon")
log = open(OUT / "estructura.txt", "w")
def p(*a):
    print(*a); print(*a, file=log); log.flush()

def abrir(ruta):
    return xr.open_zarr(fs.get_mapper(f"{BASE}/{ruta}"), consolidated=None)

# puntos buscados: el de Flood Hub y, para comparar, Yacyretá, Paraguay en Pilcomayo, Iguazú en Andresito, Corrientes
OBJ = {"FloodHub_Barranqueras": ("hybas_6120816240", -27.4312, -58.8146),
       "Parana_Ituzaingo_Yacyreta": (None, -27.48, -56.70),
       "Paraguay_Pilcomayo": (None, -25.36, -57.60),
       "Iguazu_Andresito": (None, -25.58, -53.99),
       "Parana_Corrientes": (None, -27.47, -58.86)}
try:
    p("contenido:", fs.ls(BASE))
    for sub in ("reanalysis", "reforecast"):
        try: p(sub, ":", fs.ls(f"{BASE}/{sub}"))
        except Exception as e: p(sub, "ERROR", e)
    loc = abrir("hybas_outlet_locations_UNOFFICIAL.zarr"); p("\nUBICACIONES\n", loc)
    rea = abrir("reanalysis/streamflow.zarr"); p("\nREANALISIS\n", rea)
    ids = np.asarray(loc["gauge_id"].values).astype("U24")
    latn = [v for v in loc.variables if "lat" in v.lower()][0]; lonn = [v for v in loc.variables if "lon" in v.lower()][0]
    LAT = loc[latn].values; LON = loc[lonn].values
    filas = []
    for nom, (gid, la, lo) in OBJ.items():
        d = np.hypot((LAT - la) * 111, (LON - lo) * 111 * np.cos(np.radians(la)))
        cand = np.argsort(d)[:15]
        if gid and gid in set(ids[cand]): elegido = gid
        elif gid and gid in ids: elegido = gid
        else:
            # entre los 15 más cercanos, el de mayor caudal medio (el cauce principal, no un afluente chico)
            medias = rea["streamflow"].sel(gauge_id=list(ids[cand])).sel(time=slice("2010", "2012")).mean("time").compute().values
            elegido = ids[cand][int(np.nanargmax(medias))]
        k = int(np.where(ids == elegido)[0][0])
        filas.append({"punto": nom, "gauge_id": elegido, "lat": float(LAT[k]), "lon": float(LON[k]), "dist_km": round(float(d[k]), 1)})
        p("punto", filas[-1])
    pts = pd.DataFrame(filas); pts.to_csv(OUT / "puntos.csv", index=False)
    s = rea["streamflow"].sel(gauge_id=list(pts.gauge_id)).compute().to_pandas()
    s = s.T if s.index.name == "gauge_id" else s
    s.columns = [pts.set_index("gauge_id").punto.get(c, c) for c in s.columns]
    s.round(1).to_csv(OUT / "reanalisis.csv"); p("reanálisis:", s.index.min(), s.index.max(), s.shape)
except Exception:
    p("ERROR reanálisis\n" + traceback.format_exc())
# reforecast: estructura y extracción del punto principal
try:
    for nombre in fs.ls(f"{BASE}/reforecast"):
        if not nombre.endswith(".zarr"): continue
        rf = xr.open_zarr(fs.get_mapper(nombre), consolidated=None); p("\nREFORECAST", nombre, "\n", rf)
        var = list(rf.data_vars)[0]; gid = "hybas_6120816240"
        try: gids = pd.read_csv(OUT / "puntos.csv").gauge_id.tolist()
        except Exception: gids = [gid]
        for g in gids:
            if (OUT / f"reforecast_{g}.csv").exists(): continue
            try:
                x = rf[var].sel(gauge_id=g).compute().to_dataframe().reset_index()
                x.to_csv(OUT / f"reforecast_{g}.csv", index=False); p("reforecast", g, x.shape)
            except Exception as e: p("reforecast", g, "ERROR", e)
except Exception:
    p("ERROR reforecast\n" + traceback.format_exc())
log.close()
