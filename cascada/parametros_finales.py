"""Parámetros del modelo en cascada M5 para el simulador (calibrados 2006–2025) y bandas de error por horizonte."""
import json, numpy as np, pandas as pd
from modelo_cascada import datos, ajustar1, ajustar2, h1, y2, OUT
r = json.load(open(OUT / "resumen_cascada.json")); L1 = r["retardos"]["Yacyreta_a_Barranqueras"]; l1 = r["retardos"]["Itaipu_a_Yacyreta"]; l2 = r["retardos"]["Iguazu_a_Yacyreta"]
d = datos()
p1 = ajustar1(d, "2025-12-31", L1); p2 = ajustar2(d, "2025-12-31", l1, l2)
# bandas: percentiles 5–95 del error del pronóstico operativo (caudales futuros constantes, Yacyretá proyectado),
# validación 2019–2026 con parámetros 2006–2018 (modelo_cascada.py). Antes se usaba la simulación con caudales futuros
# observados, que daba bandas demasiado anchas a 1–4 días y demasiado angostas a 7–14 días (auditoría 06/10/2026).
q05, q95 = r["bandas_operativas"]["BP05"], r["bandas_operativas"]["BP95"]
out = {"lags": {"Yacyreta": int(L1), "Itaipu": int(l1), "Iguazu": int(l2)},
       "n1": dict(zip(["K", "mu", "q0", "a", "b", "c"], map(float, p1))),
       "n2": dict(zip(["K1", "K2", "lam", "q"], map(float, p2))), "BP05": q05, "BP95": q95}
# caudal total máximo de la calibración (aviso de extrapolación en el simulador)
from modelo_cascada import msk
qt = msk(d.QY.shift(L1), p1[0]) + p1[1] * d.QP + p1[2]
out["qtmax"] = round(float(qt[(d.index >= "2006-01-01") & (d.index <= "2025-12-31") & d.H.notna()].max()))
json.dump(out, open(OUT / "parametros_M5_simulador.json", "w"), indent=1)
print(json.dumps(out, indent=1))
