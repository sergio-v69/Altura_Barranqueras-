"""
Mejora del modelo de altura en Barranqueras con machine learning.

Dos problemas distintos, cada uno con su validación honesta (walk-forward: se reentrena cada 1 de enero
con todos los datos anteriores y se evalúa el año siguiente, 2019–2026; nunca se usan datos futuros):

  A) SIMULACIÓN  — H(t) a partir solo de caudales (Itaipú, Iguazú, Paraguay). Es lo que usa el simulador
                   de escenarios. Base: ecuación M1.
  B) PRONÓSTICO  — H(t+h), h = 1..7 días, conociendo todo lo medido hasta el día t (alturas aguas arriba,
                   caudales, altura actual). Base: persistencia, M3 y M4.

Modelos probados: variantes físicas de M1, regresión dispersa (Lasso sobre una biblioteca de términos,
estilo SINDy, para obtener una ecuación legible), LightGBM, red neuronal MLP y un ensamble.
"""
from pathlib import Path
import json, warnings
import numpy as np
import pandas as pd
from scipy.optimize import least_squares
from scipy.signal import lfilter
from sklearn.linear_model import LassoCV, RidgeCV
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
import lightgbm as lgb

warnings.filterwarnings("ignore")
BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "ml" / "resultados"; OUT.mkdir(parents=True, exist_ok=True)
DAT = BASE / "datos" / "serie_integrada_diaria_2000_2026.csv"
PAR = json.load(open(BASE / "resultados" / "parametros.json"))
YEARS = list(range(2019, 2027))
HZ = list(range(1, 8))
SEED = 7


# ============================================================== datos
def despicar(h, salto=0.5, cierre=0.3):
    """Saca lecturas aisladas de un día (sube o baja > salto y al día siguiente vuelve a menos de 'cierre' del día anterior),
    típicas de errores de transcripción (p. ej. 4,87 m el 16/07/2011 entre 3,85 y 3,91)."""
    a, b = h.shift(1), h.shift(-1)
    pico = ((h - a).abs() > salto) & ((h - b).abs() > salto) & ((b - a).abs() < cierre) & (np.sign(h - a) == np.sign(h - b))
    return h.mask(pico)


def cargar():
    d = pd.read_csv(DAT, parse_dates=["fecha"], index_col="fecha").asfreq("D")
    # Iguazú: Andresito; huecos con Salto Caxias(t-1)*k (igual que M1)
    k = PAR["k_SaltoCaxias_a_Andresito"]
    d["QI"] = d.Q_Itaipu_def
    d["QG"] = d.Q_Andresito.fillna(k * d.Q_SaltoCaxias_def.shift(1))
    d["QP"] = d.Q_Pilcomayo.interpolate(limit=5)
    d["H"] = despicar(d.H_Barranqueras)
    # recorta al último día con altura observada y completa los caudales que todavía no se publicaron
    # (el ONS publica Itaipú con 1–2 días de demora): se repite el último valor, como máximo 3 días
    d = d.loc[:d.H.last_valid_index()]
    for c in ["QI", "QG", "QP"]: d[c] = d[c].interpolate(limit=3, limit_area="inside").ffill(limit=3)
    return d.loc["2001-01-01":]


def muskingum(I, K, X=0.0):
    den = K - K * X + 0.5; c0 = (-K * X + 0.5) / den; c1 = (K * X + 0.5) / den; c2 = (K - K * X - 0.5) / den
    I = np.asarray(I, float); I = pd.Series(I).interpolate().bfill().ffill().values
    return lfilter([c0, c1], [1, -c2], I - I[0]) + I[0]


def m1(d, p=None):
    p = p or PAR["M1_parametros"]; L = PAR["M1_retardos_dias"]
    I = d.QI.shift(L["Itaipu"]) + p["lambda_Iguazu"] * d.QG.shift(L["Iguazu"])
    O = muskingum(I.values, p["K_Muskingum_d"], p["X_Muskingum"])
    qt = pd.Series(O, d.index) + p["mu_Paraguay"] * d.QP.shift(L["Paraguay"]) + p["q0_m3s"]
    return p["a_m"] + p["b_m"] * np.log(qt.clip(lower=1000) / 1e4), qt


def met(o, s):
    ok = o.notna() & s.notna(); o, s = o[ok], s[ok]; e = s - o
    return {"n": int(len(o)), "RMSE_m": float(np.sqrt((e ** 2).mean())), "MAE_m": float(e.abs().mean()),
            "NSE": float(1 - (e ** 2).sum() / ((o - o.mean()) ** 2).sum()), "sesgo_m": float(e.mean()),
            "R2": float(np.corrcoef(o, s)[0, 1] ** 2) if len(o) > 2 else np.nan}


# ============================================================== A) SIMULACIÓN
def features_sim(d):
    X = pd.DataFrame(index=d.index)
    h1, qt = m1(d)
    X["H_M1"] = h1; X["lnQt"] = np.log(qt.clip(lower=1000))
    for c in ["QI", "QG", "QP"]:
        for L in [0, 2, 3, 5, 7, 10]: X[f"{c}_l{L}"] = d[c].shift(L)
        for w in [7, 15, 30, 60, 120]: X[f"{c}_m{w}"] = d[c].rolling(w, min_periods=int(w * .7)).mean()
    X["QP_share"] = d.QP / (d.QI + d.QG + d.QP)
    X["dQt7"] = qt - qt.shift(7)
    doy = d.index.dayofyear; X["sin"] = np.sin(2 * np.pi * doy / 365.25); X["cos"] = np.cos(2 * np.pi * doy / 365.25)
    return X


def m1_variantes(d, ytrain_end):
    """Recalibra M1 con datos hasta ytrain_end, con dos mejoras físicas:
       (b) dos almacenamientos distintos (Itaipú y Iguazú) y término de remanso del Paraguay;
       (c) curva H–Q con desplazamiento lento ('deriva del cauce') estimado con los residuos del último año."""
    L = PAR["M1_retardos_dias"]
    cal = (d.index >= "2006-01-01") & (d.index <= ytrain_end) & d.H.notna()
    def h_b(p):
        lam, mu, q0, K1, K2, a, b, c = p
        O = muskingum(d.QI.shift(L["Itaipu"]).values, K1) + lam * muskingum(d.QG.shift(L["Iguazu"]).values, K2)
        qt = pd.Series(O, d.index) + mu * d.QP + q0
        r = (d.QP / qt.clip(lower=1000)).fillna(0)
        return a + b * np.log(qt.clip(lower=1000) / 1e4) + c * r
    p0 = [1.0, 1.1, -2000, 4, 2, 2.4, 4.2, 0.0]
    lb = [0.3, 0.2, -8000, 0.6, 0.6, -5, 0.5, -10]; ub = [2.5, 3, 8000, 20, 20, 10, 10, 10]
    s = least_squares(lambda p: (h_b(p) - d.H)[cal].dropna().values, p0, bounds=(lb, ub), loss="soft_l1", f_scale=0.3, max_nfev=300)
    return h_b(s.x), s.x


def simulacion(d):
    X = features_sim(d)
    filas, pred = [], {k: pd.Series(np.nan, d.index) for k in ["M1", "M1b", "M1c", "LGBM_res", "Ridge", "MLP", "Ensamble"]}
    pred["M1"] = X.H_M1.copy()
    resid_m1 = d.H - X.H_M1
    for y in YEARS:
        tr_end = f"{y-1}-12-31"; te = (d.index.year == y)
        tr = (d.index >= "2006-01-01") & (d.index <= tr_end) & d.H.notna() & X.notna().all(axis=1)
        # M1b: física mejorada recalibrada cada año
        hb, pb = m1_variantes(d, tr_end)
        pred["M1b"][te] = hb[te]
        # M1c: M1b + deriva del cauce = mediana del residuo de los últimos 365 días antes del año evaluado
        last = (d.index > f"{y-2}-12-31") & (d.index <= tr_end)
        drift = float((d.H - hb)[last].median())
        pred["M1c"][te] = hb[te] + drift
        # ML sobre el residuo de M1 (híbrido): LightGBM
        Xtr, ytr = X[tr], resid_m1[tr]
        g = lgb.LGBMRegressor(n_estimators=600, learning_rate=0.03, num_leaves=31, min_child_samples=40,
                              subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0, random_state=SEED, verbose=-1)
        g.fit(Xtr, ytr)
        ok = te & X.notna().all(axis=1)
        pred["LGBM_res"][ok] = X.H_M1[ok] + g.predict(X[ok]) + 0  # sin deriva
        # Ridge sobre features (lineal) y MLP (red neuronal) sobre H directamente
        rg = make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 3, 20))).fit(Xtr, d.H[tr])
        pred["Ridge"][ok] = rg.predict(X[ok])
        mlp = make_pipeline(StandardScaler(), MLPRegressor(hidden_layer_sizes=(64, 32), alpha=1e-3, learning_rate_init=1e-3,
                                                           max_iter=400, early_stopping=True, random_state=SEED)).fit(Xtr, d.H[tr])
        pred["MLP"][ok] = mlp.predict(X[ok])
        # ensamble físico + ML: promedio de M1c y LGBM con deriva
        drift_g = float((d.H - (X.H_M1 + pd.Series(g.predict(X.fillna(0)), d.index)))[last].median())
        pred["Ensamble"][ok] = 0.5 * pred["M1c"][ok] + 0.5 * (pred["LGBM_res"][ok] + drift_g)
    v = (d.index.year >= 2019)
    for k, s in pred.items():
        filas.append({"modelo": k, **met(d.H[v], s[v])})
    return pd.DataFrame(filas).sort_values("RMSE_m"), pred, pb


# ============================================================== B) PRONÓSTICO 1–7 días
def m1_persistido(d, h):
    """H_M1(t+h) calculado en cada t usando SOLO caudales conocidos hasta t (después se mantienen constantes).
       Devuelve el incremento H_M1p(t+h) − H_M1(t)."""
    p = PAR["M1_parametros"]; L = PAR["M1_retardos_dias"]; K = p["K_Muskingum_d"]
    c0 = 0.5 / (K + 0.5); c2 = (K - 0.5) / (K + 0.5)
    I = (d.QI.shift(L["Itaipu"]) + p["lambda_Iguazu"] * d.QG.shift(L["Iguazu"])).interpolate().bfill()
    O = pd.Series(muskingum(I.values, K), d.index)
    Ot, It = O.copy(), I.copy()
    for k in range(1, h + 1):
        qi = d.QI.shift(L["Itaipu"] - k) if L["Itaipu"] - k >= 0 else d.QI
        qg = d.QG.shift(L["Iguazu"] - k) if L["Iguazu"] - k >= 0 else d.QG
        In = (qi + p["lambda_Iguazu"] * qg).fillna(It)
        Ot = c0 * In + c0 * It + c2 * Ot; It = In
    qt = Ot + p["mu_Paraguay"] * d.QP + p["q0_m3s"]
    Hp = p["a_m"] + p["b_m"] * np.log(qt.clip(lower=1000) / 1e4)
    H0, _ = m1(d)
    return Hp - H0


def features_pron(d):
    X = pd.DataFrame(index=d.index)
    X["H"] = d.H
    for L in [1, 2, 3, 5, 7]: X[f"dH_{L}"] = d.H - d.H.shift(L)
    for c in ["H_ItaIbate", "H_Ituzaingo", "H_Posadas", "H_Formosa", "H_Bermejo", "H_Pilcomayo", "H_Corrientes"]:
        s = d[c].interpolate(limit=2)
        X[c] = s
        for L in [1, 2, 3]: X[f"d{c}_{L}"] = s - s.shift(L)
    X["dIta_lag1"] = X["dH_ItaIbate_1"].shift(1); X["dIta_lag2"] = X["dH_ItaIbate_1"].shift(2)
    for c in ["QI", "QG", "QP", "Q_Yacyreta_ef"]:
        s = d[c].interpolate(limit=3)
        X[c] = s
        for L in [1, 3, 5]: X[f"d{c}_{L}"] = s - s.shift(L)
    H0, qt = m1(d)
    X["res_M1"] = d.H - H0; X["lnQt"] = np.log(qt.clip(lower=1000))
    doy = d.index.dayofyear; X["sin"] = np.sin(2 * np.pi * doy / 365.25); X["cos"] = np.cos(2 * np.pi * doy / 365.25)
    return X


def biblioteca(X, dm1):
    """Biblioteca de términos candidatos para la regresión dispersa (ecuación legible)."""
    B = pd.DataFrame(index=X.index)
    B["dM1"] = dm1
    for c in ["dH_ItaIbate_1", "dIta_lag1", "dIta_lag2", "dH_ItaIbate_3", "dH_Ituzaingo_1", "dH_Formosa_1", "dH_Bermejo_1",
              "dH_1", "dH_3", "dQI_3", "dQG_3", "dQ_Yacyreta_ef_3", "res_M1"]:
        B[c] = X[c]
    B["dM1_x_H"] = dm1 * X.H
    B["dIta_x_H"] = X.dH_ItaIbate_1 * X.H
    B["gap_Ita"] = X.H_ItaIbate - X.H          # desnivel con Itá Ibaté (pendiente de la superficie libre)
    B["gap_Ber"] = X.H_Bermejo - X.H           # desnivel con el Paraguay (remanso)
    return B


def pronostico(d):
    X = features_pron(d)
    res, preds, ecuaciones, cuant = [], {}, {}, {}
    for h in HZ:
        dm1 = m1_persistido(d, h)
        y = d.H.shift(-h) - d.H
        Xh = X.copy(); Xh["dM1"] = dm1
        B = biblioteca(X, dm1)
        P = {k: pd.Series(np.nan, d.index) for k in ["Persistencia", "M4", "Lasso", "LGBM", "MLP", "Ensamble", "q05", "q95"]}
        P["Persistencia"][:] = 0.0
        for yy in YEARS:
            tr_end = f"{yy-1}-12-31"; te = d.index.year == yy
            base = (d.index >= "2006-01-01") & (d.index <= tr_end) & y.notna()
            # M4 (referencia, misma forma que en analisis_complementario.py)
            X4 = pd.DataFrame({"a": X.dH_ItaIbate_1, "b": X.dIta_lag1, "c": X.dIta_lag2, "d": X.dH_1, "e": X.dH_Formosa_1, "f": dm1}).assign(k=1.0)
            ok4 = base & X4.notna().all(axis=1)
            b4 = np.linalg.lstsq(X4[ok4].values, y[ok4].values, rcond=None)[0]
            t4 = te & X4.notna().all(axis=1)
            if t4.any(): P["M4"][t4] = X4[t4].values @ b4
            # Lasso sobre biblioteca (ecuación legible)
            okb = base & B.notna().all(axis=1)
            las = make_pipeline(StandardScaler(), LassoCV(cv=5, alphas=40, random_state=SEED, max_iter=5000)).fit(B[okb], y[okb])
            tb = te & B.notna().all(axis=1)
            if tb.any(): P["Lasso"][tb] = las.predict(B[tb])
            # LightGBM (acepta faltantes) + cuantiles
            okg = base & Xh.H.notna()
            prm = dict(n_estimators=700, learning_rate=0.03, num_leaves=31, min_child_samples=50, subsample=0.8, subsample_freq=1,
                       colsample_bytree=0.7, reg_lambda=2.0, random_state=SEED, verbose=-1)
            g = lgb.LGBMRegressor(**prm).fit(Xh[okg], y[okg])
            tg = te & Xh.H.notna(); P["LGBM"][tg] = g.predict(Xh[tg])
            for q, nm in [(0.05, "q05"), (0.95, "q95")]:
                gq = lgb.LGBMRegressor(objective="quantile", alpha=q, **{k: v for k, v in prm.items() if k != "reg_lambda"}).fit(Xh[okg], y[okg])
                P[nm][tg] = gq.predict(Xh[tg])
            # MLP sobre features completas
            okm = base & Xh.notna().all(axis=1)
            mlp = make_pipeline(StandardScaler(), MLPRegressor(hidden_layer_sizes=(64, 32), alpha=3e-3, max_iter=300,
                                                               early_stopping=True, random_state=SEED)).fit(Xh[okm], y[okm])
            tm = te & Xh.notna().all(axis=1)
            if tm.any(): P["MLP"][tm] = mlp.predict(Xh[tm])
            if yy == YEARS[-1]:
                coefs = las[-1].coef_ / las[0].scale_; inter = las[-1].intercept_ - (coefs * las[0].mean_).sum()
                ecuaciones[h] = {"intercepto": float(inter), **{c: float(v) for c, v in zip(B.columns, coefs) if abs(v) > 1e-6}}
                last_models = (g, las, mlp, b4, Xh, B, X4, prm)
        ens = pd.concat([P["LGBM"], P["Lasso"], P["MLP"]], axis=1)
        P["Ensamble"] = ens.mean(axis=1, skipna=False).fillna(ens.mean(axis=1))
        v = d.index.year >= 2019
        obs = d.H.shift(-h)
        for k in ["Persistencia", "M4", "Lasso", "LGBM", "MLP", "Ensamble"]:
            r = met(obs[v], (d.H + P[k])[v]); r.update({"horizonte_dias": h, "modelo": k}); res.append(r)
        cov = ((obs >= d.H + P["q05"]) & (obs <= d.H + P["q95"]))[v & P["q05"].notna() & obs.notna()].mean()
        cuant[h] = {"cobertura_90": float(cov), "ancho_medio_m": float((P["q95"] - P["q05"])[v].mean())}
        preds[h] = (P, last_models)
    return pd.DataFrame(res), preds, ecuaciones, cuant, X


# ============================================================== pronóstico actual
def pronostico_actual(d, preds, X):
    t0 = d.H.last_valid_index()
    fil = []
    for h in HZ:
        P, (g, las, mlp, b4, Xh, B, X4, prm) = preds[h]
        # reentrenar con TODO el histórico (hasta t0-h) para el pronóstico operativo
        y = d.H.shift(-h) - d.H
        okg = (d.index >= "2006-01-01") & y.notna() & Xh.H.notna()
        g2 = lgb.LGBMRegressor(**prm).fit(Xh[okg], y[okg])
        q = {}
        for a in [0.05, 0.95]:
            q[a] = lgb.LGBMRegressor(objective="quantile", alpha=a, **{k: v for k, v in prm.items() if k != "reg_lambda"}).fit(Xh[okg], y[okg])
        okb = (d.index >= "2006-01-01") & y.notna() & B.notna().all(axis=1)
        las2 = make_pipeline(StandardScaler(), LassoCV(cv=5, alphas=40, random_state=SEED, max_iter=5000)).fit(B[okb], y[okb])
        okm = (d.index >= "2006-01-01") & y.notna() & Xh.notna().all(axis=1)
        mlp2 = make_pipeline(StandardScaler(), MLPRegressor(hidden_layer_sizes=(64, 32), alpha=3e-3, max_iter=300, early_stopping=True, random_state=SEED)).fit(Xh[okm], y[okm])
        xr = Xh.loc[[t0]]
        pg = float(g2.predict(xr)[0])
        pl = float(las2.predict(B.loc[[t0]].fillna(B.loc[:t0].ffill().iloc[-1]))[0])
        xm = xr.fillna(Xh.loc[:t0].ffill().iloc[[-1]].values[0][0]) if xr.isna().any(axis=None) else xr
        xm = Xh.loc[:t0].ffill().iloc[[-1]]
        pm = float(mlp2.predict(xm)[0])
        fil.append({"fecha": (t0 + pd.Timedelta(days=h)).date().isoformat(), "horizonte_dias": h,
                    "H_LGBM_m": d.H[t0] + pg, "H_Lasso_m": d.H[t0] + pl, "H_MLP_m": d.H[t0] + pm,
                    "H_Ensamble_m": d.H[t0] + np.mean([pg, pl, pm]),
                    "P05_m": d.H[t0] + float(q[0.05].predict(xr)[0]), "P95_m": d.H[t0] + float(q[0.95].predict(xr)[0])})
    return pd.DataFrame(fil), t0


def main():
    d = cargar()
    simt, simp, pb = simulacion(d)
    simt.to_csv(OUT / "A_simulacion_metricas_2019_2026.csv", index=False)
    pd.DataFrame(simp).to_csv(OUT / "A_simulacion_series.csv", index_label="fecha")
    print("\n=== A) SIMULACIÓN (solo caudales), validación walk-forward 2019–2026 ===")
    print(simt.round(3).to_string(index=False))
    print("Parámetros M1b (último año):", np.round(pb, 3))
    rt, preds, ec, cuant, X = pronostico(d)
    rt.to_csv(OUT / "B_pronostico_metricas_2019_2026.csv", index=False)
    piv = rt.pivot(index="horizonte_dias", columns="modelo", values="RMSE_m")
    piv.to_csv(OUT / "B_pronostico_RMSE_por_horizonte.csv")
    print("\n=== B) PRONÓSTICO, RMSE (m) por horizonte, walk-forward 2019–2026 ===")
    print(piv.round(3).to_string())
    print("\nCobertura de la banda 90 % (cuantiles LightGBM):", {h: round(v["cobertura_90"], 3) for h, v in cuant.items()})
    json.dump({"ecuaciones_lasso": ec, "cuantiles": cuant, "M1b_param": list(map(float, pb))}, open(OUT / "ecuaciones_y_cuantiles.json", "w"), indent=2, ensure_ascii=False)
    hoy, t0 = pronostico_actual(d, preds, X)
    hoy.to_csv(OUT / "pronostico_actual_ML.csv", index=False)
    print(f"\n=== Pronóstico ML desde {t0.date()} (H = {d.H[t0]:.2f} m) ===")
    print(hoy.round(2).to_string(index=False))
    for h in [1, 2, 3]: print(f"Ecuación Lasso h={h}:", {k: round(v, 4) for k, v in ec[h].items()})
    pd.to_pickle({"d": d, "simp": simp, "preds_P": {h: preds[h][0] for h in HZ}}, OUT / "_cache.pkl")


if __name__ == "__main__":
    main()
