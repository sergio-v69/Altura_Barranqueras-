"""¿Mejora M5 si en vez de suponer caudales futuros constantes usa la tendencia del pronóstico GRRR?
Variantes (validación 2019-01 a 2023-06, fuera del período de calibración de M5):
  base: caudales constantes (operativo);  P: Paraguay sigue la tendencia GRRR;  PG: Paraguay e Iguazú;  PGY: y Yacyretá.
Tendencia = Q_medido_hoy × GRRR(k)/GRRR(0). Escribe analisis/grrr/m5_con_grrr.json."""
import json, sys, numpy as np, pandas as pd
from pathlib import Path
B = Path(__file__).resolve().parents[1]; G = B / "analisis/grrr"; sys.path.insert(0, str(B / "cascada"))
import modelo_cascada as mc
pts = pd.read_csv(G / "puntos.csv").set_index("punto").gauge_id
def rf(p): return pd.read_csv(G / f"reforecast_{pts[p]}.csv", parse_dates=["issue_time"]).pivot(index="issue_time", columns="lead_time", values="streamflow")
RP, RG, RY = rf("Paraguay_Pilcomayo"), rf("Iguazu_Andresito"), rf("Parana_Ituzaingo_Yacyreta")
rr = json.load(open(mc.OUT / "resumen_cascada.json")); L1 = rr["retardos"]["Yacyreta_a_Barranqueras"]; l1 = rr["retardos"]["Itaipu_a_Yacyreta"]; l2 = rr["retardos"]["Iguazu_a_Yacyreta"]
d = mc.datos(); p1 = mc.ajustar1(d, mc.CAL[1], L1); p2 = mc.ajustar2(d, mc.CAL[1], l1, l2)
fechas = [f for f in RP.index if pd.Timestamp("2019-01-01") <= f <= pd.Timestamp("2023-06-23")]
VAR = ["base", "P", "PG", "PGY"]; E = {v: {k: [] for k in range(1, 8)} for v in VAR}
for f in fechas:
    t = d.index.get_indexer([f])[0]
    if t < 80 or not np.isfinite(d.H.values[t]): continue
    for v in VAR:
        loc = d.iloc[t - 80:t + 31].copy(); tt = 80
        for c in ["QI", "QG", "QP", "QY"]: loc.iloc[tt + 1:, loc.columns.get_loc(c)] = np.nan
        for c in ["QI", "QG", "QP"]: loc[c] = loc[c].ffill()
        def tend(col, R):
            r = R.loc[f]; base = loc[col].iloc[tt]
            for k in range(1, 31): loc.iloc[tt + k, loc.columns.get_loc(col)] = base * r[min(k, 7)] / r[0]
        if "P" in v: tend("QP", RP)
        if "G" in v: tend("QG", RG)
        qh = mc.y2(p2, loc, l1=l1, l2=l2); qy = loc.QY.copy(); qy.iloc[tt + 1:] = qy.iloc[tt] + (qh.iloc[tt + 1:] - qh.iloc[tt]); loc["QY"] = qy
        if "Y" in v: tend("QY", RY)
        hh = mc.h1(p1, loc, lag=L1).values; H0 = d.H.values[t]
        for k in range(1, 8):
            o = d.H.values[t + k]
            if np.isfinite(o) and np.isfinite(hh[tt + k]) and np.isfinite(hh[tt]): E[v][k].append(abs(H0 + hh[tt + k] - hh[tt] - o))
out = [{"dias": k, "n": len(E["base"][k]), **{f"EMA_{v}_m": round(float(np.mean(E[v][k])), 3) for v in VAR}} for k in range(1, 8)]
json.dump(out, open(G / "m5_con_grrr.json", "w"), indent=1); print(pd.DataFrame(out).to_string(index=False))
