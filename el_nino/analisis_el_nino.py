"""
Análisis restringido a El Niño (ONI de NOAA ≥ +0,5 durante ≥5 trimestres móviles; episodio 2026 en curso incluido).
  A) Hidrología de Barranqueras y de sus aportes en El Niño frente al resto.
  B) Previsión de Itaipú a partir de Porto Primavera y Jupiá, solo en El Niño (validación dejando un episodio afuera).
  C) Modelo en cascada M5 calibrado solo con El Niño vs. con todos los años, evaluado en días de El Niño
     (simulación y pronóstico 1–14 días; validación dejando un episodio afuera).
"""
import json, sys, warnings
from pathlib import Path
import numpy as np, pandas as pd
from scipy.optimize import least_squares
from sklearn.linear_model import RidgeCV
AQUI = Path(__file__).resolve().parent; AB = AQUI.parent
sys.path.insert(0, str(AB / "cascada"))
from modelo_cascada import datos, h1, y2, msk           # noqa
warnings.filterwarnings("ignore")
OUT = AQUI / "resultados"; OUT.mkdir(exist_ok=True)
L1, l1, l2 = 2, 0, 0

def episodios(d, extra_meses=0):
    o = pd.read_csv(AQUI / "ONI_NOAA_mensual.csv", parse_dates=["mes"], index_col="mes")
    ep = o.episodio.dropna()
    ser = pd.Series(None, d.index, dtype=object)
    for e, g in ep.groupby(ep):
        a = g.index.min(); b = g.index.max() + pd.offsets.MonthEnd(1 + extra_meses)
        ser[(d.index >= a) & (d.index <= b)] = e
    a = pd.Timestamp("2026-05-01"); ser[d.index >= a] = "2026-05/en curso"   # ONI ≥0,5 desde AMJ 2026 (2,16 en JAS)
    return ser

def fit1(d, m):   # forma adoptada: Qt = Musk[Q_Y(t−L1)] + Q_Paraguay (μ = 1, q0 = 0, c = 0)
    g = lambda q: h1([q[0], 1.0, 0.0, q[1], q[2], 0.0], d, lag=L1)
    x = least_squares(lambda q: (g(q) - d.H)[m].dropna().values, [3, 1.2, 4.6], bounds=([0.6, -5, .5], [15, 10, 10]), loss="soft_l1", f_scale=.3).x
    return np.array([x[0], 1.0, 0.0, x[1], x[2], 0.0])
def fit2(d, m):
    f = lambda p: ((y2(p, d, l1=l1, l2=l2) - d.QY)[m].dropna().values) / 1000
    return least_squares(f, [1.5, 1.5, 1.3, 600], bounds=([.6, .6, .3, -8000], [15, 15, 3, 8000]), loss="soft_l1", f_scale=1).x
rmse = lambda e: float(np.sqrt(np.nanmean(np.square(e))))

def pron(d, p1, p2, idx, HZ=range(1, 15)):
    err = {h: [] for h in HZ}
    for t in idx:
        loc = d.iloc[t - 80:t + 15].copy(); tt = 80
        for c in ["QI", "QG", "QP", "QY"]: loc.iloc[tt + 1:, loc.columns.get_loc(c)] = np.nan
        for c in ["QI", "QG", "QP"]: loc[c] = loc[c].ffill()
        qh = y2(p2, loc, l1=l1, l2=l2); qy = loc.QY.copy(); qy.iloc[tt + 1:] = qy.iloc[tt] + (qh.iloc[tt + 1:] - qh.iloc[tt]); loc["QY"] = qy
        hh = h1(p1, loc, lag=L1).values; H0 = d.H.values[t]
        for h in HZ:
            o = d.H.values[t + h]
            if not np.isnan(o): err[h].append(H0 + hh[tt + h] - hh[tt] - o)
    return err

def main():
    d = datos(); ons = pd.read_csv(AB / "datos/ONS_Jupia_PortoPrimavera_Itaipu_2000_2026.csv", parse_dates=["fecha"], index_col="fecha")
    m = pd.read_csv(AB / "datos/serie_integrada_diaria_2000_2026.csv", parse_dates=["fecha"], index_col="fecha")
    d["QYa"] = m.Q_Yacyreta_af.reindex(d.index)
    R = {}
    for nombre, extra in [("estricto", 0), ("mas3meses", 3)]:
        ep = episodios(d, extra); en = ep.notna()
        res = {}
        # ---------- A) hidrología
        def est(mask):
            H = d.H[mask]
            return {"dias": int(mask.sum()), "H_media_m": round(H.mean(), 2), "H_P90_m": round(H.quantile(.9), 2), "H_max_m": round(H.max(), 2),
                    "dias_sobre_alerta_pct": round(100 * (H >= 6).mean(), 1), "Q_Itaipu_media": round(d.QI[mask].mean()), "Q_Iguazu_media": round(d.QG[mask].mean()),
                    "Q_Paraguay_media": round(d.QP[mask].mean()), "Q_Yacyreta_media": round(d.QY[mask].mean()), "Q_PPrimavera_media": round(d.QPP[mask].mean())}
        base = d.index >= "2006-01-01"
        res["hidrologia"] = {"El Niño": est(en & base), "Resto": est(~en & base)}
        res["picos_por_episodio"] = {e: {"H_max_m": round(float(d.H[ep == e].max()), 2), "fecha": str(d.H[ep == e].idxmax().date()) if d.H[ep == e].notna().any() else None}
                                     for e in ep.dropna().unique()}
        # ---------- B) Itaipú desde Porto Primavera y Jupiá
        A, Df, P, J = ons.Q_Itaipu_afl.reindex(d.index).interpolate(limit=5), d.QI, d.QPP, d.QJ
        epB = ep.copy(); filas = {}
        for h in [1, 3, 5, 7, 10]:
            y = Df.shift(-h) - Df
            X = pd.DataFrame({"dP1": P - P.shift(1), "dP3": P - P.shift(3), "dJ1": J - J.shift(1), "dJ3": J - J.shift(3), "gap": P - Df, "gapJ": J - Df,
                              "dA1": A - A.shift(1), "dD1": Df - Df.shift(1), "AD": A - Df})
            ok = X.notna().all(axis=1) & y.notna()
            ee, pp = [], []
            for e in epB.dropna().unique():
                te = ok & (epB == e); tr = ok & en & (epB != e)
                if te.sum() < 20: continue
                mdl = RidgeCV(alphas=np.logspace(-2, 4, 20)).fit(X[tr], y[tr])
                ee.append(mdl.predict(X[te]) - y[te]); pp.append(y[te])
            ee = np.concatenate(ee); pp = np.concatenate(pp)
            # mismo modelo entrenado con todos los años (sin el episodio evaluado)
            eall = []
            for e in epB.dropna().unique():
                te = ok & (epB == e); tr = ok & (epB != e)
                if te.sum() < 20: continue
                eall.append(RidgeCV(alphas=np.logspace(-2, 4, 20)).fit(X[tr], y[tr]).predict(X[te]) - y[te])
            eall = np.concatenate(eall)
            filas[h] = {"persistencia": round(rmse(pp)), "modelo_solo_Nino": round(rmse(ee)), "modelo_todos": round(rmse(eall)),
                        "mejora_solo_Nino_pct": round(100 * (1 - rmse(ee) / rmse(pp)))}
        res["itaipu_desde_PP_Jupia_descarga_m3s"] = filas
        res["corr_cambios_diarios_def_afl"] = {"El Niño": round(float(Df.diff()[en].corr(A.diff()[en])), 3), "Resto": round(float(Df.diff()[~en].corr(A.diff()[~en])), 3)}
        res["participacion_PP_en_Itaipu"] = {"El Niño": round(float((P / A)[en].mean()), 2), "Resto": round(float((P / A)[~en].mean()), 2)}
        # ---------- C) M5 calibrado solo con El Niño vs todos (dejando un episodio afuera)
        cal = (d.index >= "2006-01-01") & d.H.notna() & d.QY.notna()
        sim = {"M5_todos": [], "M5_solo_Nino": [], "obs": []}; prn = {"M5_todos": {h: [] for h in range(1, 15)}, "M5_solo_Nino": {h: [] for h in range(1, 15)}}
        eps = [e for e in ep.dropna().unique() if (ep == e)[cal].sum() > 30 and e >= "2006"]
        for e in eps:
            te = (ep == e).values
            for clave, msk_ in [("M5_todos", cal & ~te), ("M5_solo_Nino", cal & en.values & ~te)]:
                p1 = fit1(d, msk_); p2 = fit2(d, msk_ & d.QY.notna())
                hs = h1(p1, d, QY=y2(p2, d, l1=l1, l2=l2), lag=L1)
                sim[clave].append((hs - d.H)[te & d.H.notna().values].values)
                idx = np.where(te & d.H.notna().values)[0]; idx = idx[(idx > 90) & (idx < len(d) - 15)][::2]
                er = pron(d, p1, p2, idx)
                for h in er: prn[clave][h] += er[h]
        res["M5_episodios_evaluados"] = eps
        res["M5_simulacion_RMSE_m"] = {k: round(rmse(np.concatenate(v)), 3) for k, v in sim.items() if k != "obs"}
        res["M5_simulacion_sesgo_m"] = {k: round(float(np.nanmean(np.concatenate(v))), 3) for k, v in sim.items() if k != "obs"}
        res["M5_pronostico_RMSE_m"] = {k: {h: round(rmse(v[h]), 3) for h in [1, 2, 3, 5, 7, 10, 14]} for k, v in prn.items()}
        # parámetros calibrados con todos los episodios El Niño (para el simulador)
        p1 = fit1(d, cal & en.values); p2 = fit2(d, cal & en.values & d.QY.notna())
        res["M5_param_El_Nino"] = {"n1": dict(zip(["K", "mu", "q0", "a", "b", "c"], map(float, p1))), "n2": dict(zip(["K1", "K2", "lam", "q"], map(float, p2)))}
        R[nombre] = res
        print(f"\n===== {nombre} =====\n", json.dumps({k: v for k, v in res.items() if k != "M5_param_El_Nino"}, indent=1, ensure_ascii=False))
    json.dump(R, open(OUT / "resumen_el_nino.json", "w"), indent=1, ensure_ascii=False, default=float)

if __name__ == "__main__":
    main()
