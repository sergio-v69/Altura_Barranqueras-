"""
Modelo en cascada (M5) para Barranqueras, con la estructura hidrológica propuesta:
  Nivel 1  Barranqueras ← Yacyretá efluente (tránsito) + Paraguay inferior (remanso)
  Nivel 2  Yacyretá     ← Itaipú (descarga) + Iguazú/Andresito (tránsito)
  Nivel 3  Itaipú afl.  ← Porto Primavera / Jupiá (señal anticipatoria)
Calibración 2006–2018; validación 2019–2026 (simulación y pronóstico a 1–14 días con
corrección de estado), comparada con M1b. Sin doble conteo: cada nivel usa solo la rama inmediata aguas arriba.
"""
import json, sys, warnings
from pathlib import Path
import numpy as np, pandas as pd
from scipy.optimize import least_squares
B = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(B / "ml"))
from ml_barranqueras import cargar, muskingum, met, PAR      # noqa
from ml_iter2 import m1b_h, m1b_persistido                   # noqa
warnings.filterwarnings("ignore")
OUT = B / "cascada" / "resultados"; OUT.mkdir(parents=True, exist_ok=True)
CAL = ("2006-01-01", "2018-12-31"); VAL = ("2019-01-01", "2026-12-31"); HZ = range(1, 15)

def datos():
    d = cargar()
    m = pd.read_csv(B / "datos/serie_integrada_diaria_2000_2026.csv", parse_dates=["fecha"], index_col="fecha")
    ons = pd.read_csv(B / "datos/ONS_Jupia_PortoPrimavera_Itaipu_2000_2026.csv", parse_dates=["fecha"], index_col="fecha")
    d["QY"] = m.Q_Yacyreta_ef.reindex(d.index).interpolate(limit=5).ffill(limit=3)
    d["QPP"] = ons.Q_PPrimavera_def.reindex(d.index).interpolate(limit=5).ffill(limit=3)
    d["QJ"] = ons.Q_Jupia_def.reindex(d.index).interpolate(limit=5).ffill(limit=3)
    d["QIa"] = ons.Q_Itaipu_afl.reindex(d.index).interpolate(limit=5).ffill(limit=3)
    return d

def msk(s, K):   # Muskingum (embalse lineal) sobre una serie con huecos rellenos
    return pd.Series(muskingum(s.interpolate().bfill().ffill().values, K), s.index)

# ---------------- Nivel 1: H ← Yacyretá + Paraguay
def h1(p, d, QY=None, lag=4):
    K, mu, q0, a, b, c = p
    QY = d.QY if QY is None else QY
    qt = (msk(QY.shift(lag), K) + mu * d.QP + q0).clip(lower=1000)
    return a + b * np.log(qt / 1e4) + c * (d.QP / qt).fillna(0)

def ajustar1(d, fin, lag):
    m = (d.index >= CAL[0]) & (d.index <= fin) & d.H.notna() & d.QY.notna()
    f = lambda p: (h1(p, d, lag=lag) - d.H)[m].dropna().values
    # Forma adoptada (auditoría 06/10/2026): Qt = Musk[Q_Y(t−lag)] + Q_Paraguay (μ = 1, q0 = 0, sin término c·QP/Qt).
    # Con μ, q0 y c libres los parámetros no son identificables (μ–c r = −0,96) y q0 cambia de signo entre años;
    # la forma reducida rinde igual o mejor en la validación walk-forward y sus parámetros son estables.
    g = lambda q: h1([q[0], 1.0, 0.0, q[1], q[2], 0.0], d, lag=lag)
    s = least_squares(lambda q: (g(q) - d.H)[m].dropna().values, [3, 1.2, 4.6], bounds=([0.6, -5, 0.5], [15, 10, 10]),
                      loss="soft_l1", f_scale=0.3)
    return np.array([s.x[0], 1.0, 0.0, s.x[1], s.x[2], 0.0])

# ---------------- Nivel 2: Yacyretá ← Itaipú + Iguazú
def y2(p, d, QI=None, QG=None, l1=1, l2=1):
    K1, K2, lam, q = p
    QI = d.QI if QI is None else QI; QG = d.QG if QG is None else QG
    return msk(QI.shift(l1), K1) + lam * msk(QG.shift(l2), K2) + q

def ajustar2(d, fin, l1, l2):
    m = (d.index >= CAL[0]) & (d.index <= fin) & d.QY.notna()
    f = lambda p: ((y2(p, d, l1=l1, l2=l2) - d.QY)[m].dropna().values) / 1000
    return least_squares(f, [1, 1, 1, 500], bounds=([0.6, 0.6, 0.3, -8000], [15, 15, 3, 8000]), loss="soft_l1", f_scale=1).x

# ---------------- Nivel 3: Itaipú afluente ← Porto Primavera (+ Jupiá)
def i3(p, d, l=2):
    K, al, q = p
    return al * msk(d.QPP.shift(l), K) + q

def ajustar3(d, fin, l):
    m = (d.index >= CAL[0]) & (d.index <= fin) & d.QIa.notna()
    f = lambda p: ((i3(p, d, l) - d.QIa)[m].dropna().values) / 1000
    return least_squares(f, [2, 1, 2000], bounds=([0.6, 0.2, -8000], [15, 3, 15000]), loss="soft_l1", f_scale=1).x

def rmse(o, s):
    k = o.notna() & s.notna(); return float(np.sqrt(((o[k] - s[k]) ** 2).mean()))

def main():
    d = datos(); v = (d.index >= VAL[0])
    res = {}
    # --- elegir retardos con la calibración
    best1 = min(((rmse(d.H[(d.index <= CAL[1]) & (d.index >= CAL[0])], h1(ajustar1(d, CAL[1], L), d, lag=L)[(d.index <= CAL[1]) & (d.index >= CAL[0])]), L) for L in [2, 3, 4, 5, 6]))
    L1 = best1[1]
    best2 = min(((rmse(d.QY[d.index <= CAL[1]], y2(ajustar2(d, CAL[1], a, b), d, l1=a, l2=b)[d.index <= CAL[1]]), a, b) for a in [0, 1, 2, 3] for b in [0, 1, 2]))
    l1, l2 = best2[1], best2[2]
    best3 = min(((rmse(d.QIa[d.index <= CAL[1]], i3(ajustar3(d, CAL[1], L), d, L)[d.index <= CAL[1]]), L) for L in [0, 1, 2, 3, 4, 5]))
    L3 = best3[1]
    p1 = ajustar1(d, CAL[1], L1); p2 = ajustar2(d, CAL[1], l1, l2); p3 = ajustar3(d, CAL[1], L3)
    res["retardos"] = {"Yacyreta_a_Barranqueras": L1, "Itaipu_a_Yacyreta": l1, "Iguazu_a_Yacyreta": l2, "PPrimavera_a_Itaipu": L3}
    res["param_nivel1"] = dict(zip(["K_d", "mu_Paraguay", "q0", "a", "b", "c_remanso"], map(float, p1)))
    res["param_nivel2"] = dict(zip(["K_Itaipu_d", "K_Iguazu_d", "lambda_Iguazu", "q_incremental"], map(float, p2)))
    res["param_nivel3"] = dict(zip(["K_d", "alfa_PP", "q_incremental"], map(float, p3)))
    # --- simulación 2019–2026 con parámetros 2006–2018
    pb = [json.load(open(B / "ml/resultados/iter2_resumen.json"))["M1b_param_2006_2018"][k] for k in ["lambda", "mu", "q0", "K_Itaipu", "K_Iguazu", "a", "b", "c_remanso"]]
    Hm1b, _ = m1b_h(d, pb)
    H5 = h1(p1, d, lag=L1)                                  # con Yacyretá observado
    QYs = y2(p2, d, l1=l1, l2=l2); H5c = h1(p1, d, QY=QYs, lag=L1)   # solo con Itaipú/Iguazú/Paraguay
    sim = {}
    for n, s in [("M1b (2006–2018)", Hm1b), ("M5 nivel 1: Yacyretá observado + Paraguay", H5), ("M5 cascada: Itaipú+Iguazú→Yacyretá→Barranqueras", H5c)]:
        r = met(d.H[v], s[v]); sim[n] = {k: round(float(x), 3) for k, x in r.items() if k in ("RMSE_m", "MAE_m", "NSE", "sesgo_m")}
    res["simulacion_2019_2026"] = sim
    res["nivel2_RMSE_Yacyreta_m3s"] = round(rmse(d.QY[v], QYs[v]))
    res["nivel3_RMSE_ItaipuAfl_m3s"] = round(rmse(d.QIa[v], i3(p3, d, L3)[v]))
    res["nivel3_NSE"] = round(1 - ((d.QIa[v] - i3(p3, d, L3)[v]) ** 2).sum() / ((d.QIa[v] - d.QIa[v].mean()) ** 2).sum(), 3)
    # --- pronóstico con información hasta t (entradas posteriores: persistencia o nivel superior)
    idx = np.where(v & d.H.notna().values)[0]; idx = idx[idx < len(d) - 15]
    QI, QG, QP, QY, QPP = (d[c].values.copy() for c in ["QI", "QG", "QP", "QY", "QPP"])
    QIaHat = i3(p3, d, L3).values
    err = {k: {h: [] for h in HZ} for k in ["Persistencia", "M1b", "M5 sin señal Brasil", "M5 + Porto Primavera"]}
    dm1b = {h: m1b_persistido(d, pb, h).values for h in HZ}
    for t in idx:
        H0 = d.H.values[t]
        for h in HZ:
            o = d.H.values[t + h]
            if np.isnan(o): continue
            err["Persistencia"][h].append(H0 - o)
            if not np.isnan(dm1b[h][t]): err["M1b"][h].append(H0 + dm1b[h][t] - o)
        for clave, senal in [("M5 sin señal Brasil", False), ("M5 + Porto Primavera", True)]:
            w = slice(t - 80, t + 15)
            loc = d.iloc[w].copy(); tt = 80
            for c in ["QI", "QG", "QP", "QY"]:
                loc.iloc[tt + 1:, loc.columns.get_loc(c)] = np.nan
            loc["QG"] = loc.QG.ffill(); loc["QP"] = loc.QP.ffill()
            if senal:   # Itaipú futuro = último + cambio previsto del afluente por Porto Primavera
                fut = QI[t - 80 + tt] + (QIaHat[t - 80 + tt + 1:t + 15] - QIaHat[t - 80 + tt])
                loc.iloc[tt + 1:, loc.columns.get_loc("QI")] = fut
            loc["QI"] = loc.QI.ffill()
            qyhat = y2(p2, loc, l1=l1, l2=l2)
            qy = loc.QY.copy()
            qy.iloc[tt + 1:] = qy.iloc[tt] + (qyhat.iloc[tt + 1:] - qyhat.iloc[tt])
            loc["QY"] = qy
            hh = h1(p1, loc, lag=L1).values
            for h in HZ:
                o = d.H.values[t + h]
                if not np.isnan(o) and not np.isnan(hh[tt + h]): err[clave][h].append(H0 + (hh[tt + h] - hh[tt]) - o)
    tab = pd.DataFrame({k: {h: np.sqrt(np.mean(np.square(e[h]))) for h in HZ} for k, e in err.items()}).round(3)
    tab.index.name = "horizonte_dias"; tab.to_csv(OUT / "pronostico_RMSE_por_horizonte.csv")
    res["pronostico_RMSE_m"] = tab.to_dict()
    # bandas operativas: percentiles 5–95 de (observado − pronóstico) con el mismo procedimiento que usa el simulador
    # (parámetros 2006–2018, caudales futuros constantes, Yacyretá proyectado por el nivel 2), validación 2019–2026
    e = {h: -np.array(err["M5 sin señal Brasil"][h]) for h in HZ}
    res["bandas_operativas"] = {"BP05": [round(float(np.quantile(e[h], .05)), 3) for h in HZ],
                                "BP95": [round(float(np.quantile(e[h], .95)), 3) for h in HZ],
                                "n": [int(len(e[h])) for h in HZ]}
    json.dump(res, open(OUT / "resumen_cascada.json", "w"), indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in res.items() if k != "pronostico_RMSE_m"}, indent=1, ensure_ascii=False)); print(tab)

if __name__ == "__main__":
    main()
