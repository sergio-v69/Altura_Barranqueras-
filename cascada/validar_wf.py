"""Validación walk-forward (recalibración anual) del modelo en cascada y prueba de las nuevas series como variables de LightGBM."""
import json, sys, warnings
import numpy as np, pandas as pd, lightgbm as lgb
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from modelo_cascada import datos, ajustar1, ajustar2, h1, y2, B, OUT, met
sys.path.insert(0, str(B / "ml"))
from ml_iter2 import features2, BASEP, m1_variantes
warnings.filterwarnings("ignore")
r = json.load(open(OUT / "resumen_cascada.json")); L1 = r["retardos"]["Yacyreta_a_Barranqueras"]; l1 = r["retardos"]["Itaipu_a_Yacyreta"]; l2 = r["retardos"]["Iguazu_a_Yacyreta"]
d = datos()
S = {k: pd.Series(np.nan, d.index) for k in ["M1b", "M5n1", "M5c"]}
for y in range(2019, 2027):
    fin = f"{y-1}-12-31"; te = d.index.year == y
    p1 = ajustar1(d, fin, L1); p2 = ajustar2(d, fin, l1, l2)
    S["M5n1"][te] = h1(p1, d, lag=L1)[te]
    S["M5c"][te] = h1(p1, d, QY=y2(p2, d, l1=l1, l2=l2), lag=L1)[te]
    hb, _ = m1_variantes(d, fin); S["M1b"][te] = hb[te]
v = d.index.year >= 2019
wf = {k: {a: round(float(b), 3) for a, b in met(d.H[v], s[v]).items() if a in ("RMSE_m", "NSE", "sesgo_m")} for k, s in S.items()}
print("walk-forward simulación:", json.dumps(wf, indent=1))
pd.DataFrame(S).to_csv(OUT / "simulacion_walkforward.csv", index_label="fecha")
# ---- LightGBM con y sin las nuevas series (mismos hiperparámetros de iter2)
j = json.load(open(B / "ml/resultados/iter2_resumen.json")); pb = [j["M1b_param_2006_2018"][k] for k in ["lambda", "mu", "q0", "K_Itaipu", "K_Iguazu", "a", "b", "c_remanso"]]
p1 = ajustar1(d, "2018-12-31", L1)
filas = []
for h in range(1, 8):
    X = features2(d, pb, h); y = d.H.shift(-h) - d.H
    Xn = X.copy()
    for c in ["QY", "QPP", "QJ"]:
        s = d[c]; Xn[c] = s
        for L in [1, 3, 5]: Xn[f"d{c}_{L}"] = s - s.shift(L)
    hy = h1(p1, d, lag=L1); Xn["H_M5n1"] = hy; Xn["res_M5"] = d.H - hy
    # cambio de M5 nivel 1 esperado con el Yacyretá ya observado (retardo L1): H5(t+h) usa QY hasta t+h−L1
    Xn["dM5"] = hy.shift(-min(h, L1)) - hy if h <= L1 else hy.shift(-L1) - hy
    hp = j["hiperparametros"][str(h)]; P = {"base": [], "nuevas": []}
    for yy in range(2019, 2027):
        base = (d.index >= "2006-01-01") & (d.index <= f"{yy-1}-12-31") & y.notna() & X.H.notna(); te = (d.index.year == yy) & X.H.notna() & y.notna()
        for k, XX in [("base", X), ("nuevas", Xn)]:
            g = lgb.LGBMRegressor(**hp, **BASEP).fit(XX[base], y[base]); P[k].append((g.predict(XX[te]) - y[te]).values)
    filas.append({"h": h, **{k: float(np.sqrt(np.mean(np.concatenate(v) ** 2))) for k, v in P.items()}})
t = pd.DataFrame(filas).set_index("h").round(3); print(t); t.to_csv(OUT / "lgbm_con_nuevas_series.csv")
json.dump({"walkforward_simulacion": wf, "lgbm_RMSE": t.to_dict()}, open(OUT / "validacion_walkforward.json", "w"), indent=1, ensure_ascii=False)
