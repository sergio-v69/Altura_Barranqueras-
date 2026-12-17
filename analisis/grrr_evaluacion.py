"""Evaluación del GRRR (Google Flood Hub) contra la base de Barranqueras. Lee analisis/grrr/*.csv y datos/barranqueras.db.
1) Reanálisis (1980–2023): caudal simulado vs. medido (Yacyretá, Paraguay en Pilcomayo, Iguazú en Andresito, total en Barranqueras).
2) Relación caudal GRRR → altura en Barranqueras (curva ajustada con el reanálisis 2000–2015).
3) Reforecast (2016–2023, anticipación 1–7 días): error de la altura pronosticada con GRRR (corregida con la altura del día)
   contra la persistencia y contra M5 en las mismas fechas. Escribe analisis/grrr/evaluacion.json y figuras PNG."""
import json, sqlite3, shutil, tempfile, sys, numpy as np, pandas as pd
from pathlib import Path
B = Path(__file__).resolve().parents[1]; G = B / "analisis/grrr"
tmp = Path(tempfile.mkdtemp()) / "b.db"; shutil.copy(B / "datos/barranqueras.db", tmp)
d = pd.read_sql("select fecha,H_Barranqueras H,Q_Yacyreta_ef QY,Q_Pilcomayo QP,Q_Andresito QG from serie", sqlite3.connect(tmp), parse_dates=["fecha"]).set_index("fecha").asfreq("D")
g = pd.read_csv(G / "reanalisis.csv", parse_dates=["fecha"]).set_index("fecha")
R = {}
def met(o, s):
    m = o.notna() & s.notna(); o, s = o[m], s[m]
    return {"n": int(m.sum()), "sesgo_%": round(100 * (s.mean() / o.mean() - 1), 1), "r": round(float(np.corrcoef(o, s)[0, 1]), 3),
            "NSE": round(float(1 - ((o - s) ** 2).sum() / ((o - o.mean()) ** 2).sum()), 3), "KGE_beta": round(float(s.mean() / o.mean()), 3)}
# 1) caudales
R["reanalisis"] = {"Yacyretá": met(d.QY, g.Q_Yacyreta), "Paraguay": met(d.QP, g.Q_Paraguay), "Iguazú": met(d.QG, g.Q_Iguazu),
                   "Total Barranqueras (Yac+Py, 2 días antes)": met((d.QY + d.QP).shift(2), g.Q_Barranqueras)}
# 2) curva caudal GRRR -> altura (polinomio de grado 2 en ln Q), calibrada 2000–2015
x = pd.concat([d.H, g.Q_Barranqueras], axis=1).dropna()
cal = x["2000":"2015"]; val = x["2016":]
c = np.polyfit(np.log(cal.Q_Barranqueras), cal.H, 2); hq = lambda q: np.polyval(c, np.log(q))
R["curva_altura"] = {"coef_ln": [round(float(v), 5) for v in c],
                     "error_altura_val_2016_2023_m": {"sesgo": round(float((hq(val.Q_Barranqueras) - val.H).mean()), 2), "EMA": round(float((hq(val.Q_Barranqueras) - val.H).abs().mean()), 2)},
                     "umbrales_FloodHub_en_altura_m": {k: round(float(hq(q)), 2) for k, q in [("Advertencia 38.095", 38095), ("Peligro 44.734", 44734), ("Extrema 51.829", 51829)]}}
# 3) reforecast: altura = H0 + [h(Qlead) - h(Qlead0)]
rf = pd.read_csv(G / "reforecast_hybas_6120816240.csv", parse_dates=["issue_time"]).pivot(index="issue_time", columns="lead_time", values="streamflow")
E = {k: {"GRRR": [], "persistencia": []} for k in range(1, 8)}
for t, fila in rf.iterrows():
    H0 = d.H.get(t)
    if H0 is None or not np.isfinite(H0): continue
    for k in range(1, 8):
        o = d.H.get(t + pd.Timedelta(days=k))
        if o is None or not np.isfinite(o) or not np.isfinite(fila[k]): continue
        E[k]["GRRR"].append(H0 + hq(fila[k]) - hq(fila[0]) - o); E[k]["persistencia"].append(H0 - o)
# M5 general en las mismas fechas (procedimiento de cascada/bandas_30_dias.py)
sys.path.insert(0, str(B / "cascada")); import modelo_cascada as mc
from bandas_30_dias import pron
rr = json.load(open(mc.OUT / "resumen_cascada.json")); L1 = rr["retardos"]["Yacyreta_a_Barranqueras"]; l1 = rr["retardos"]["Itaipu_a_Yacyreta"]; l2 = rr["retardos"]["Iguazu_a_Yacyreta"]
dm = mc.datos(); p1 = mc.ajustar1(dm, mc.CAL[1], L1); p2 = mc.ajustar2(dm, mc.CAL[1], l1, l2)
fechas = set(rf.index); idx = np.array([i for i, f in enumerate(dm.index) if f in fechas and np.isfinite(dm.H.values[i])]); idx = idx[(idx >= 80) & (idx < len(dm) - 31)]
em = pron(dm, p1, p2, idx, mc.h1, mc.y2, L1, l1, l2)
tab = []
for k in range(1, 8):
    a, b, m5 = np.abs(E[k]["GRRR"]), np.abs(E[k]["persistencia"]), np.abs(em[k])
    tab.append({"dias": k, "n": len(a), "EMA_GRRR_m": round(float(a.mean()), 3), "EMA_persistencia_m": round(float(b.mean()), 3), "EMA_M5_m": round(float(m5.mean()), 3),
                "P90_GRRR_m": round(float(np.quantile(a, .9)), 3), "P90_M5_m": round(float(np.quantile(m5, .9)), 3)})
R["reforecast_2016_2023"] = tab
# crecidas: días con H >= 5,5 m al emitir
cre = []
for k in (3, 5, 7):
    eg, ep = [], []
    for t, fila in rf.iterrows():
        H0 = d.H.get(t); o = d.H.get(t + pd.Timedelta(days=k))
        if H0 is None or o is None or not (np.isfinite(H0) and np.isfinite(o)) or H0 < 5.5: continue
        eg.append(abs(H0 + hq(fila[k]) - hq(fila[0]) - o)); ep.append(abs(H0 - o))
    cre.append({"dias": k, "n": len(eg), "EMA_GRRR_m": round(float(np.mean(eg)), 3) if eg else None, "EMA_persistencia_m": round(float(np.mean(ep)), 3) if ep else None})
R["reforecast_crecidas_H>=5.5"] = cre
json.dump(R, open(G / "evaluacion.json", "w"), indent=1, ensure_ascii=False)
print(json.dumps(R, indent=1, ensure_ascii=False))
# figura
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
f, ax = plt.subplots(2, 1, figsize=(11, 7))
y = pd.concat([(d.QY + d.QP).shift(2).rename("Yacyretá + Paraguay medido (2 días antes)"), g.Q_Barranqueras.rename("GRRR Barranqueras")], axis=1)["2014":"2023"]
y.plot(ax=ax[0], lw=1); ax[0].set_ylabel("m³/s"); ax[0].set_title("Caudal total en Barranqueras: GRRR vs. medido")
pd.DataFrame(tab).set_index("dias")[["EMA_GRRR_m", "EMA_M5_m", "EMA_persistencia_m"]].plot(ax=ax[1], marker="o"); ax[1].set_ylabel("error medio absoluto (m)"); ax[1].set_title("Error de la altura pronosticada, 2016–2023")
plt.tight_layout(); plt.savefig(G / "evaluacion.png", dpi=110)
