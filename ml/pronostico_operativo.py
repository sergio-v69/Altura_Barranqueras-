"""
Pronóstico operativo de machine learning (1–7 días) para Barranqueras.

Lo llama el servidor local después de actualizar la base de datos. Reentrena los modelos de la
iteración 2 (LightGBM + ecuación dispersa Lasso + cuantiles) con TODOS los datos disponibles hasta el
último día con altura observada, usando los hiperparámetros, pesos del ensamble y ajuste conformal
que ya se eligieron en la validación 2019–2026 (ml/resultados/iter2_resumen.json y B2_predicciones_h*.csv).
No vuelve a hacer la búsqueda de hiperparámetros, así tarda pocos minutos.

Uso:  python ml/pronostico_operativo.py            → escribe ml/resultados/pronostico_operativo.json y .csv
"""
import json, sys, time, warnings
from pathlib import Path
import numpy as np, pandas as pd
import lightgbm as lgb
from sklearn.linear_model import LassoCV
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ml_barranqueras import cargar, biblioteca, HZ, SEED, OUT      # noqa: E402
from ml_iter2 import features2, BASEP                              # noqa: E402
warnings.filterwarnings("ignore")


def parametros():
    j = json.load(open(OUT / "iter2_resumen.json", encoding="utf-8"))
    pb = [j["M1b_param_2006_2018"][k] for k in ["lambda", "mu", "q0", "K_Itaipu", "K_Iguazu", "a", "b", "c_remanso"]]
    guard = {}
    for h in HZ:
        f = OUT / f"B2_predicciones_h{h}.csv"
        if f.exists():
            p = pd.read_csv(f, parse_dates=["fecha"], index_col="fecha")
            qn = float((p.lo - p.lo_c).dropna().iloc[-1])        # ajuste conformal del último año validado
        else:                                                    # copia liviana (repositorio de la app)
            qn = json.load(open(OUT / "qn_conformal.json"))[str(h)]
        guard[h] = dict(hp=j["hiperparametros"][str(h)], wg=j["cobertura"][str(h)]["peso_LGBM"], qn=qn)
    return pb, guard


def main():
    t_ini = time.time()
    d = cargar(); pb, guard = parametros()
    t0 = d.H.last_valid_index(); H0 = float(d.H[t0]); fil = []
    qb = {k: v for k, v in BASEP.items() if k != "reg_lambda"}
    for h in HZ:
        X = features2(d, pb, h); y = d.H.shift(-h) - d.H; hp = guard[h]["hp"]
        ok = (d.index >= "2006-01-01") & y.notna() & X.H.notna()
        g = lgb.LGBMRegressor(**hp, **BASEP).fit(X[ok], y[ok])
        B = biblioteca(X, X.dM1b); okl = ok & B.notna().all(axis=1)
        las = make_pipeline(StandardScaler(), LassoCV(cv=5, alphas=40, random_state=SEED, max_iter=5000)).fit(B[okl], y[okl])
        qlo = lgb.LGBMRegressor(objective="quantile", alpha=0.05, **hp, **qb).fit(X[ok], y[ok])
        qhi = lgb.LGBMRegressor(objective="quantile", alpha=0.95, **hp, **qb).fit(X[ok], y[ok])
        x = X.loc[[t0]]; b = B.loc[:t0].ffill().loc[[t0]]
        pg = float(g.predict(x)[0]); pl = float(las.predict(b)[0]); w = guard[h]["wg"]; qn = guard[h]["qn"]
        pe = w * pg + (1 - w) * pl
        fil.append({"fecha": (t0 + pd.Timedelta(days=h)).date().isoformat(), "horizonte_dias": h,
                    "H_pronostico_m": round(H0 + pe, 3), "H_LGBM_m": round(H0 + pg, 3), "H_ecuacion_Lasso_m": round(H0 + pl, 3),
                    "banda90_inf_m": round(H0 + min(float(qlo.predict(x)[0]) - qn, pe - 0.02), 3),
                    "banda90_sup_m": round(H0 + max(float(qhi.predict(x)[0]) + qn, pe + 0.02), 3)})
        print(f"  h={h}: {H0 + pe:.2f} m", flush=True)
    df = pd.DataFrame(fil); df.to_csv(OUT / "pronostico_operativo.csv", index=False)
    out = {"emision": t0.date().isoformat(), "altura_inicial_m": H0, "segundos": round(time.time() - t_ini, 1), "pronostico": fil}
    json.dump(out, open(OUT / "pronostico_operativo.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"Pronóstico ML emitido con datos al {t0.date()} ({out['segundos']} s)")


if __name__ == "__main__":
    main()
