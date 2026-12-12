"""Parámetros M5 'modo El Niño' (calibrados solo con días de El Niño + 3 meses, 2006–2026) y bandas de error por horizonte
(simulación dejando un episodio afuera, evaluada solo en días de El Niño)."""
import json, numpy as np, pandas as pd
from analisis_el_nino import datos, episodios, fit1, fit2, h1, y2, pron, L1, l1, l2, OUT
d = datos(); ep = episodios(d, 3); en = ep.notna().values
cal = (d.index >= "2006-01-01") & d.H.notna() & d.QY.notna()
S = pd.Series(np.nan, d.index); ERR = {h: [] for h in range(1, 15)}
for e in ep.dropna().unique():
    te = (ep == e).values
    if (te & cal).sum() < 30: continue
    m = cal & en & ~te; p1 = fit1(d, m); p2 = fit2(d, m)
    S[te] = h1(p1, d, QY=y2(p2, d, l1=l1, l2=l2), lag=L1)[te]
    # pronóstico operativo (caudales futuros constantes) en los días del episodio dejado afuera
    idx = np.where(te & cal & d.H.notna().values)[0]; idx = idx[(idx >= 80) & (idx < len(d) - 15)]
    for h, v in pron(d, p1, p2, idx).items(): ERR[h] += [x for x in v if np.isfinite(x)]
# bandas: percentiles 5–95 de (observado − pronóstico operativo), validación dejando cada episodio afuera
q05 = [round(float(np.quantile(-np.array(ERR[h]), .05)), 3) for h in range(1, 15)]
q95 = [round(float(np.quantile(-np.array(ERR[h]), .95)), 3) for h in range(1, 15)]
m = cal & en; p1 = fit1(d, m); p2 = fit2(d, m)
out = {"lags": {"Yacyreta": L1, "Itaipu": l1, "Iguazu": l2}, "n1": dict(zip(["K", "mu", "q0", "a", "b", "c"], map(float, p1))),
       "n2": dict(zip(["K1", "K2", "lam", "q"], map(float, p2))), "BP05": q05, "BP95": q95,
       "RMSE_sim_dejando_episodio": round(float(np.sqrt(((S - d.H)[en] ** 2).mean())), 3),
       "RMSE_pron_dejando_episodio": {h: round(float(np.sqrt(np.mean(np.square(ERR[h])))), 3) for h in (1, 2, 3, 5, 7, 10, 14)}}
json.dump(out, open(OUT / "parametros_M5_El_Nino.json", "w"), indent=1); print(json.dumps(out, indent=1))
