"""
Dos métodos más de aprendizaje automático para pronosticar la altura en Barranqueras a 1–7 días:

  · NEURAL  — red neuronal (perceptrón multicapa, scikit-learn MLPRegressor). Ensamble de 5 redes con
              distinta semilla; entradas estandarizadas; aprende el CAMBIO de altura a h días.
  · ÁRBOLES — bosque de árboles de decisión: promedio de Random Forest y Extra Trees (árboles
              independientes promediados; distinto del boosting de LightGBM, que ya usa el proyecto).

Los dos usan las mismas variables que el pronóstico LightGBM de la iteración 2 (ml_iter2.features2):
altura actual y sus variaciones, alturas aguas arriba (Itá Ibaté, Corrientes, Formosa, Bermejo…),
caudales y sus variaciones, y el incremento que da la ecuación física M1b con los caudales ya medidos.
Los hiperparámetros se eligen solo con 2016–2018 (entrenando con 2006–2015), como en la iteración 2.

Validación walk-forward 2019–2026: cada 1 de enero se reentrena con todo lo anterior y se pronostica el
año siguiente; nunca se usan datos posteriores a la fecha del pronóstico. Las bandas del 90 % salen de los
errores de esa validación (cuantiles 5 y 95 % del error por horizonte).

  python ml/modelos_neural_arboles.py --validar     → ml/resultados/C_neural_arboles_*.csv / .json (≈15–30 min)
  python ml/modelos_neural_arboles.py --operativo   → ml/resultados/pronostico_neural_arboles.json (≈1–2 min)
"""
import json, sys, time, warnings
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.ensemble import ExtraTreesRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ml_barranqueras import cargar, HZ, SEED, OUT, YEARS          # noqa: E402
from ml_iter2 import features2                                   # noqa: E402
from pronostico_operativo import parametros                      # noqa: E402
warnings.filterwarnings("ignore")

RES = OUT / "C_neural_arboles_resumen.json"
GRID_NN = [dict(hidden_layer_sizes=(64, 32), alpha=1e-3), dict(hidden_layer_sizes=(32,), alpha=1e-2),
           dict(hidden_layer_sizes=(128, 64), alpha=1e-2)]
GRID_AR = [dict(min_samples_leaf=5, max_features=0.5), dict(min_samples_leaf=15, max_features=0.4),
           dict(min_samples_leaf=3, max_features=0.7)]
SEMILLAS = (SEED, 11, 23, 37, 51)


def neural(hp, semillas=SEMILLAS):
    return [make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                          MLPRegressor(**hp, learning_rate_init=1e-3, max_iter=400, early_stopping=True,
                                       validation_fraction=0.12, n_iter_no_change=20, random_state=s)) for s in semillas]


def arboles(hp, n=200):
    imp = lambda m: make_pipeline(SimpleImputer(strategy="median"), m)
    return [imp(RandomForestRegressor(n_estimators=n, **hp, n_jobs=-1, random_state=SEED)),
            imp(ExtraTreesRegressor(n_estimators=n, **hp, n_jobs=-1, random_state=SEED))]


def ajustar(ms, X, y):
    return [m.fit(X, y) for m in ms]


def predecir(ms, X):
    return np.mean([m.predict(X) for m in ms], axis=0)


def elegir(fab, grid, X, y):
    tr = (X.index >= "2006-01-01") & (X.index <= "2015-12-31") & y.notna() & X.H.notna()
    va = (X.index >= "2016-01-01") & (X.index <= "2018-12-31") & y.notna() & X.H.notna()
    res = []
    for hp in grid:
        ms = ajustar(fab(hp) if fab is arboles else fab(hp, SEMILLAS[:2]), X[tr], y[tr])
        res.append((float(np.sqrt(((predecir(ms, X[va]) - y[va]) ** 2).mean())), hp))
    return min(res, key=lambda r: r[0])


def validar():
    t_ini = time.time(); d = cargar(); pb, _ = parametros()
    filas, resumen, series = [], {"metodo": __doc__.strip().splitlines()[0], "horizontes": {}}, {}
    for h in HZ:
        X = features2(d, pb, h); y = d.H.shift(-h) - d.H
        rn, hpn = elegir(neural, GRID_NN, X, y); ra, hpa = elegir(arboles, GRID_AR, X, y)
        P = pd.DataFrame(index=d.index, columns=["Neural", "Arboles"], dtype=float)
        for yy in YEARS:
            tr = (d.index >= "2006-01-01") & (d.index <= f"{yy-1}-12-31") & y.notna() & X.H.notna()
            te = (d.index.year == yy) & X.H.notna()
            if not te.any(): continue
            P.loc[te, "Neural"] = predecir(ajustar(neural(hpn), X[tr], y[tr]), X[te])
            P.loc[te, "Arboles"] = predecir(ajustar(arboles(hpa), X[tr], y[tr]), X[te])
            print(f"  h={h} {yy} ({time.time() - t_ini:.0f} s)", flush=True)
        ok = (d.index.year >= YEARS[0]) & y.notna() & P.notna().all(axis=1)
        lg = pd.read_csv(OUT / f"B2_predicciones_h{h}.csv", parse_dates=["fecha"], index_col="fecha").reindex(d.index)
        ok &= lg.LGBM2.notna()
        e = {k: (P[k] - y)[ok] for k in P} | {"LightGBM": (lg.LGBM2 - y)[ok], "Persistencia": (-y)[ok],
                                             "Ensamble 3": ((P.Neural + P.Arboles + lg.LGBM2) / 3 - y)[ok]}
        fila = {"horizonte_dias": h, "n": int(ok.sum())}
        for k, v in e.items():
            fila[f"RMSE_{k}"] = round(float(np.sqrt((v ** 2).mean())), 4); fila[f"MAE_{k}"] = round(float(v.abs().mean()), 4)
        alto = ok & (d.H >= 6.0)
        for k in ("Neural", "Arboles", "LightGBM"):
            fila[f"RMSE_{k}_sobre_6m"] = round(float(np.sqrt((e[k][alto[ok]] ** 2).mean())), 4)
        filas.append(fila)
        resumen["horizontes"][str(h)] = {
            "neural": {"hp": {k: list(v) if isinstance(v, tuple) else v for k, v in hpn.items()}, "rmse_2016_2018": round(rn, 4),
                       "error_p05": round(float(e["Neural"].quantile(.05)), 4), "error_p95": round(float(e["Neural"].quantile(.95)), 4)},
            "arboles": {"hp": hpa, "rmse_2016_2018": round(ra, 4),
                        "error_p05": round(float(e["Arboles"].quantile(.05)), 4), "error_p95": round(float(e["Arboles"].quantile(.95)), 4)}}
        P.assign(LightGBM=lg.LGBM2, y=y)[ok].to_csv(OUT / f"C_predicciones_h{h}.csv", float_format="%.4f")
        print(f"h={h}: Neural {fila['RMSE_Neural']:.3f} · Árboles {fila['RMSE_Arboles']:.3f} · LightGBM {fila['RMSE_LightGBM']:.3f} · "
              f"Persistencia {fila['RMSE_Persistencia']:.3f} m", flush=True)
    t = pd.DataFrame(filas); t.to_csv(OUT / "C_neural_arboles_RMSE.csv", index=False)
    resumen["segundos"] = round(time.time() - t_ini); resumen["tabla"] = filas
    json.dump(resumen, open(RES, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(t.to_string(index=False))


def operativo():
    t_ini = time.time(); d = cargar(); pb, _ = parametros()
    R = json.load(open(RES, encoding="utf-8"))["horizontes"]
    t0 = d.H.last_valid_index(); H0 = float(d.H[t0]); fil = []
    for h in HZ:
        X = features2(d, pb, h); y = d.H.shift(-h) - d.H; r = R[str(h)]
        ok = (d.index >= "2006-01-01") & y.notna() & X.H.notna(); x = X.loc[[t0]]
        hpn = {k: tuple(v) if isinstance(v, list) else v for k, v in r["neural"]["hp"].items()}
        pn = float(predecir(ajustar(neural(hpn), X[ok], y[ok]), x)[0])
        pa = float(predecir(ajustar(arboles(r["arboles"]["hp"]), X[ok], y[ok]), x)[0])
        f = (t0 + pd.Timedelta(days=h)).date().isoformat()
        fil.append({"fecha": f, "horizonte_dias": h,
                    "H_neural_m": round(H0 + pn, 3), "neural_inf_m": round(H0 + pn + r["neural"]["error_p05"], 3),
                    "neural_sup_m": round(H0 + pn + r["neural"]["error_p95"], 3),
                    "H_arboles_m": round(H0 + pa, 3), "arboles_inf_m": round(H0 + pa + r["arboles"]["error_p05"], 3),
                    "arboles_sup_m": round(H0 + pa + r["arboles"]["error_p95"], 3)})
        print(f"  h={h}: neural {H0 + pn:.2f} · árboles {H0 + pa:.2f} m", flush=True)
    out = {"emision": t0.date().isoformat(), "altura_inicial_m": H0, "segundos": round(time.time() - t_ini, 1), "pronostico": fil}
    json.dump(out, open(OUT / "pronostico_neural_arboles.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"Pronóstico neural y árboles emitido con datos al {t0.date()} ({out['segundos']} s)")


if __name__ == "__main__":
    validar() if "--validar" in sys.argv else operativo()
