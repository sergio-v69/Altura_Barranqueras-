"""
Iteración 2:
  - Simulación: híbrido M1b (física mejorada) + corrección LightGBM del residuo; apilado con Ridge.
  - Pronóstico: features con M1b persistido, tendencia de Itá Ibaté, Yacyretá afluente; ajuste de
    hiperparámetros de LightGBM con validación interna temporal (2016–2018, nunca 2019+);
    ensamble ponderado por desempeño interno; bandas con calibración conformal (CQR) usando solo
    años anteriores al evaluado.
"""
import json, itertools, warnings
import numpy as np, pandas as pd
import lightgbm as lgb
from sklearn.linear_model import RidgeCV, LassoCV
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from ml_barranqueras import (cargar, m1, m1_variantes, features_sim, features_pron, biblioteca, m1_persistido,
                             met, muskingum, PAR, YEARS, HZ, SEED, OUT)
warnings.filterwarnings("ignore")


# ------------------------------------------------------------ física mejorada fija (M1b calibrada 2006–2018)
def m1b_param(d):
    _, pb = m1_variantes(d, "2018-12-31")
    return pb


def m1b_h(d, pb, QI=None, QG=None, QP=None):
    L = PAR["M1_retardos_dias"]; lam, mu, q0, K1, K2, a, b, c = pb
    QI = d.QI if QI is None else QI; QG = d.QG if QG is None else QG; QP = d.QP if QP is None else QP
    O = muskingum(QI.shift(L["Itaipu"]).values, K1) + lam * muskingum(QG.shift(L["Iguazu"]).values, K2)
    qt = pd.Series(O, d.index) + mu * QP + q0
    return a + b * np.log(qt.clip(lower=1000) / 1e4) + c * (QP / qt.clip(lower=1000)).fillna(0), qt


def m1b_persistido(d, pb, h):
    """Incremento de M1b a h días usando solo caudales conocidos en t (después constantes)."""
    L = PAR["M1_retardos_dias"]; lam, mu, q0, K1, K2, a, b, c = pb
    def tr(Q, lag, K):
        c0 = 0.5 / (K + 0.5); c2 = (K - 0.5) / (K + 0.5)
        I = Q.shift(lag).interpolate().bfill(); O = pd.Series(muskingum(I.values, K), d.index); It = I.copy()
        for k in range(1, h + 1):
            In = (Q.shift(lag - k) if lag - k >= 0 else Q).fillna(It)
            O = c0 * In + c0 * It + c2 * O; It = In
        return O
    qt = tr(d.QI, L["Itaipu"], K1) + lam * tr(d.QG, L["Iguazu"], K2) + mu * d.QP + q0
    Hp = a + b * np.log(qt.clip(lower=1000) / 1e4) + c * (d.QP / qt.clip(lower=1000)).fillna(0)
    H0, _ = m1b_h(d, pb)
    return Hp - H0


# ------------------------------------------------------------ A) simulación híbrida
def simulacion2(d):
    X = features_sim(d)
    pred = {k: pd.Series(np.nan, d.index) for k in ["M1b", "M1b+LGBM", "Ridge", "Apilado"]}
    for y in YEARS:
        tr_end = f"{y-1}-12-31"; te = d.index.year == y
        hb, pb = m1_variantes(d, tr_end)
        Xb = X.copy(); Xb["H_M1b"] = hb
        tr = (d.index >= "2006-01-01") & (d.index <= tr_end) & d.H.notna() & Xb.notna().all(axis=1)
        ok = te & Xb.notna().all(axis=1)
        pred["M1b"][te] = hb[te]
        g = lgb.LGBMRegressor(n_estimators=400, learning_rate=0.03, num_leaves=15, min_child_samples=80, subsample=0.8,
                              subsample_freq=1, colsample_bytree=0.7, reg_lambda=5.0, random_state=SEED, verbose=-1)
        g.fit(Xb[tr], (d.H - hb)[tr])
        pred["M1b+LGBM"][ok] = hb[ok] + g.predict(Xb[ok])
        rg = make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 3, 20))).fit(Xb[tr], d.H[tr])
        pred["Ridge"][ok] = rg.predict(Xb[ok])
        pred["Apilado"][ok] = 0.5 * pred["M1b+LGBM"][ok] + 0.5 * pred["Ridge"][ok]
    v = d.index.year >= 2019
    t = pd.DataFrame([{"modelo": k, **met(d.H[v], s[v])} for k, s in pred.items()]).sort_values("RMSE_m")
    return t, pred


# ------------------------------------------------------------ B) pronóstico
def features2(d, pb, h):
    X = features_pron(d)
    X["dM1"] = m1_persistido(d, h)
    X["dM1b"] = m1b_persistido(d, pb, h)
    s = d.H_ItaIbate.interpolate(limit=2)
    X["Ita_tend7"] = (s - s.shift(7)) / 7
    X["Ita_acel"] = (s - s.shift(1)) - (s.shift(1) - s.shift(2))
    X["gap_Ita"] = s - d.H
    X["gap_Ber"] = d.H_Bermejo.interpolate(limit=2) - d.H
    qa = d.Q_Yacyreta_af.interpolate(limit=3)
    X["dQYaf_1"] = qa - qa.shift(1); X["dQYaf_3"] = qa - qa.shift(3)
    X["dQG_1"] = d.QG - d.QG.shift(1); X["dQG_2"] = d.QG - d.QG.shift(2)
    return X


GRID = [dict(num_leaves=nl, min_child_samples=mc, learning_rate=lr, n_estimators=ne)
        for nl, mc, lr, ne in [(15, 50, 0.03, 600), (31, 50, 0.03, 700), (31, 100, 0.02, 1000), (63, 80, 0.02, 900), (15, 100, 0.05, 400)]]
BASEP = dict(subsample=0.8, subsample_freq=1, colsample_bytree=0.7, reg_lambda=2.0, random_state=SEED, verbose=-1)


def ajustar_hiper(X, y):
    tr = (X.index >= "2006-01-01") & (X.index <= "2015-12-31") & y.notna() & X.H.notna()
    va = (X.index >= "2016-01-01") & (X.index <= "2018-12-31") & y.notna() & X.H.notna()
    best = None
    for g in GRID:
        m = lgb.LGBMRegressor(**g, **BASEP).fit(X[tr], y[tr])
        r = float(np.sqrt(((m.predict(X[va]) - y[va]) ** 2).mean()))
        if best is None or r < best[0]: best = (r, g)
    return best[1], best[0]


def pronostico2(d, pb):
    res, cobert, guard, ecu = [], {}, {}, {}
    for h in HZ:
        X = features2(d, pb, h); y = d.H.shift(-h) - d.H
        hp, rva = ajustar_hiper(X, y)
        B = biblioteca(X, X.dM1b)
        # pesos del ensamble con validación interna 2016–2018
        tr = (X.index >= "2006-01-01") & (X.index <= "2015-12-31") & y.notna()
        va = (X.index >= "2016-01-01") & (X.index <= "2018-12-31") & y.notna()
        g0 = lgb.LGBMRegressor(**hp, **BASEP).fit(X[tr & X.H.notna()], y[tr & X.H.notna()])
        okb = tr & B.notna().all(axis=1); okv = va & B.notna().all(axis=1)
        l0 = make_pipeline(StandardScaler(), LassoCV(cv=5, alphas=40, random_state=SEED, max_iter=5000)).fit(B[okb], y[okb])
        eg = ((g0.predict(X[okv]) - y[okv]) ** 2).mean(); el = ((l0.predict(B[okv]) - y[okv]) ** 2).mean()
        wg = (1 / eg) / (1 / eg + 1 / el)
        P = {k: pd.Series(np.nan, d.index) for k in ["LGBM2", "Lasso2", "Ensamble2", "lo", "hi", "lo_c", "hi_c"]}
        scores = []   # puntajes conformales de años ya evaluados
        for yy in YEARS:
            tr_end = f"{yy-1}-12-31"; te = d.index.year == yy
            base = (d.index >= "2006-01-01") & (d.index <= tr_end) & y.notna()
            okg = base & X.H.notna(); tg = te & X.H.notna()
            g = lgb.LGBMRegressor(**hp, **BASEP).fit(X[okg], y[okg]); P["LGBM2"][tg] = g.predict(X[tg])
            okl = base & B.notna().all(axis=1); tl = te & B.notna().all(axis=1)
            las = make_pipeline(StandardScaler(), LassoCV(cv=5, alphas=40, random_state=SEED, max_iter=5000)).fit(B[okl], y[okl])
            if tl.any(): P["Lasso2"][tl] = las.predict(B[tl])
            P["Ensamble2"][tg] = wg * P["LGBM2"][tg] + (1 - wg) * P["Lasso2"][tg].fillna(P["LGBM2"][tg])
            qp = {k: v for k, v in hp.items()}; qb = {k: v for k, v in BASEP.items() if k != "reg_lambda"}
            # CQR: cuantiles entrenados hasta yy-2, calibrados con el año yy-1 + años previos ya evaluados
            okq = (d.index >= "2006-01-01") & (d.index <= f"{yy-2}-12-31") & y.notna() & X.H.notna()
            cal = (d.index.year == yy - 1) & y.notna() & X.H.notna()
            qlo = lgb.LGBMRegressor(objective="quantile", alpha=0.05, **qp, **qb).fit(X[okq], y[okq])
            qhi = lgb.LGBMRegressor(objective="quantile", alpha=0.95, **qp, **qb).fit(X[okq], y[okq])
            sc = np.maximum(qlo.predict(X[cal]) - y[cal], y[cal] - qhi.predict(X[cal]))
            allsc = np.r_[sc, *scores] if scores else sc
            qn = float(np.quantile(allsc, 0.90 * (1 + 1 / len(allsc))))
            P["lo"][tg] = qlo.predict(X[tg]); P["hi"][tg] = qhi.predict(X[tg])
            P["lo_c"][tg] = P["lo"][tg] - qn; P["hi_c"][tg] = P["hi"][tg] + qn
            ev = te & y.notna() & X.H.notna()
            scores.append(np.maximum(P["lo"][ev] - y[ev], y[ev] - P["hi"][ev]).values)
            if yy == YEARS[-1]:
                c = las[-1].coef_ / las[0].scale_; it = las[-1].intercept_ - (c * las[0].mean_).sum()
                ecu[h] = {"intercepto": float(it), **{k: float(v) for k, v in zip(B.columns, c) if abs(v) > 1e-4}}
                guard[h] = dict(hp=hp, wg=wg, qn=qn)
        v = d.index.year >= 2019; obs = d.H.shift(-h)
        for k in ["LGBM2", "Lasso2", "Ensamble2"]:
            r = met(obs[v], (d.H + P[k])[v]); r.update(horizonte_dias=h, modelo=k); res.append(r)
        okc = v & obs.notna() & P["lo"].notna()
        cobert[h] = {"sin_calibrar": float(((obs >= d.H + P["lo"]) & (obs <= d.H + P["hi"]))[okc].mean()),
                     "conformal": float(((obs >= d.H + P["lo_c"]) & (obs <= d.H + P["hi_c"]))[okc].mean()),
                     "ancho_conformal_m": float((P["hi_c"] - P["lo_c"])[okc].mean()), "RMSE_valid_interna": rva, "peso_LGBM": wg}
        pd.DataFrame(P).to_csv(OUT / f"B2_predicciones_h{h}.csv", index_label="fecha")
    return pd.DataFrame(res), cobert, guard, ecu


def pronostico_hoy(d, pb, guard):
    t0 = d.H.last_valid_index(); fil = []
    for h in HZ:
        X = features2(d, pb, h); y = d.H.shift(-h) - d.H; hp = guard[h]["hp"]
        ok = (d.index >= "2006-01-01") & y.notna() & X.H.notna()
        g = lgb.LGBMRegressor(**hp, **BASEP).fit(X[ok], y[ok])
        B = biblioteca(X, X.dM1b); okl = ok & B.notna().all(axis=1)
        las = make_pipeline(StandardScaler(), LassoCV(cv=5, alphas=40, random_state=SEED, max_iter=5000)).fit(B[okl], y[okl])
        qb = {k: v for k, v in BASEP.items() if k != "reg_lambda"}
        qlo = lgb.LGBMRegressor(objective="quantile", alpha=0.05, **hp, **qb).fit(X[ok], y[ok])
        qhi = lgb.LGBMRegressor(objective="quantile", alpha=0.95, **hp, **qb).fit(X[ok], y[ok])
        x = X.loc[[t0]]; b = B.loc[:t0].ffill().loc[[t0]]
        pg = float(g.predict(x)[0]); pl = float(las.predict(b)[0]); w = guard[h]["wg"]; qn = guard[h]["qn"]
        pe = w * pg + (1 - w) * pl
        fil.append({"fecha": (t0 + pd.Timedelta(days=h)).date().isoformat(), "horizonte_dias": h,
                    "H_pronostico_m": d.H[t0] + pe, "H_LGBM_m": d.H[t0] + pg, "H_ecuacion_Lasso_m": d.H[t0] + pl,
                    "banda90_inf_m": d.H[t0] + min(float(qlo.predict(x)[0]) - qn, pe - 0.02),
                    "banda90_sup_m": d.H[t0] + max(float(qhi.predict(x)[0]) + qn, pe + 0.02)})
    return pd.DataFrame(fil), t0


def main():
    d = cargar()
    t, sp = simulacion2(d)
    a1 = pd.read_csv(OUT / "A_simulacion_metricas_2019_2026.csv")
    tab = pd.concat([a1, t]).drop_duplicates("modelo", keep="last").sort_values("RMSE_m")
    tab.to_csv(OUT / "A_simulacion_metricas_iter2.csv", index=False)
    pd.DataFrame(sp).to_csv(OUT / "A2_simulacion_series.csv", index_label="fecha")
    print("=== A) SIMULACIÓN iter 2 ===\n", tab.round(3).to_string(index=False))
    pb = m1b_param(d)
    r, cob, guard, ecu = pronostico2(d, pb)
    b1 = pd.read_csv(OUT / "B_pronostico_metricas_2019_2026.csv")
    allr = pd.concat([b1, r]); allr.to_csv(OUT / "B_pronostico_metricas_iter2.csv", index=False)
    piv = allr.pivot(index="horizonte_dias", columns="modelo", values="RMSE_m"); piv.to_csv(OUT / "B_pronostico_RMSE_iter2.csv")
    print("\n=== B) RMSE (m) por horizonte, iter 1 + iter 2 ===\n", piv.round(3).to_string())
    print("\nCobertura banda 90 %:", json.dumps({h: {k: round(v, 3) if isinstance(v, float) else v for k, v in c.items()} for h, c in cob.items()}, indent=0))
    hoy, t0 = pronostico_hoy(d, pb, guard)
    hoy.to_csv(OUT / "pronostico_actual_ML_iter2.csv", index=False)
    print(f"\n=== Pronóstico desde {t0.date()} ===\n", hoy.round(2).to_string(index=False))
    json.dump({"M1b_param_2006_2018": dict(zip(["lambda", "mu", "q0", "K_Itaipu", "K_Iguazu", "a", "b", "c_remanso"], map(float, pb))),
               "cobertura": cob, "hiperparametros": {h: g["hp"] for h, g in guard.items()},
               "ecuacion_lasso": ecu}, open(OUT / "iter2_resumen.json", "w"), indent=2, ensure_ascii=False, default=float)
    for h in [1, 2, 3]: print("Lasso h", h, {k: round(v, 3) for k, v in ecu[h].items()})
    print("M1b 2006–2018:", np.round(pb, 3))


if __name__ == "__main__":
    main()
