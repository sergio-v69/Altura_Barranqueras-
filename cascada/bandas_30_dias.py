"""Bandas de error del pronóstico operativo de M5 a 1–30 días (antes 1–14) para las dos calibraciones.
Mismo procedimiento que modelo_cascada.py y el_nino/parametros_el_nino.py: caudales futuros constantes,
Yacyretá proyectado por el nivel 2, corrección de estado con la altura del día de emisión.
  General: parámetros 2006–2018, validación 2019–2026.
  El Niño: dejando cada episodio afuera, evaluado solo en días de El Niño (+3 meses).
Los percentiles empíricos por horizonte se suavizan con un polinomio cúbico en escala log-log (ajuste por mínimos cuadrados), porque
los saltos de un día a otro del percentil son ruido de muestreo (días consecutivos muy correlacionados) y
producían quiebres en las curvas de la banda. Escribe cascada/resultados/bandas_30_dias.json."""
import json, sys, numpy as np
from pathlib import Path
from scipy.optimize import curve_fit
B = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(B / "cascada")); sys.path.insert(0, str(B / "el_nino"))
HZ = range(1, 31)

def pron(d, p1, p2, idx, h1, y2, L1, l1, l2):
    err = {h: [] for h in HZ}
    for t in idx:
        loc = d.iloc[t - 80:t + 31].copy(); tt = 80
        for c in ["QI", "QG", "QP", "QY"]: loc.iloc[tt + 1:, loc.columns.get_loc(c)] = np.nan
        for c in ["QI", "QG", "QP"]: loc[c] = loc[c].ffill()
        qh = y2(p2, loc, l1=l1, l2=l2); qy = loc.QY.copy(); qy.iloc[tt + 1:] = qy.iloc[tt] + (qh.iloc[tt + 1:] - qh.iloc[tt]); loc["QY"] = qy
        hh = h1(p1, loc, lag=L1).values; H0 = d.H.values[t]
        for h in HZ:
            o = d.H.values[t + h]
            if np.isfinite(o) and np.isfinite(hh[tt + h]): err[h].append(o - (H0 + hh[tt + h] - hh[tt]))   # observado − pronóstico
    return err

def suavizar(q):
    """Polinomio cúbico en log(|error|) vs log(horizonte): sigue la forma en S de los primeros días y es suave y creciente."""
    k = np.arange(1, len(q) + 1); y = np.abs(np.array(q)); s = np.sign(np.median(q))
    c = np.polyfit(np.log(k), np.log(y), 3); f = np.maximum.accumulate(np.exp(np.polyval(c, np.log(k))))
    return [round(float(s * x), 3) for x in f], [round(float(x), 5) for x in c], round(float(np.abs(f - y).max()), 3)

def resumen(err, nom):
    q05 = [float(np.quantile(err[h], .05)) for h in HZ]; q95 = [float(np.quantile(err[h], .95)) for h in HZ]
    s05, c05, r05 = suavizar(q05); s95, c95, r95 = suavizar(q95)
    print(nom, 'n', [len(err[h]) for h in (1, 14, 30)], 'desvío máx del ajuste P05', r05, 'P95', r95)
    return {"BP05": s05, "BP95": s95, "BP05_empirico": [round(x, 3) for x in q05], "BP95_empirico": [round(x, 3) for x in q95],
            "ajuste_loglog_cubico": {"P05": c05, "P95": c95}, "desvio_max_ajuste_m": [r05, r95], "n": [len(err[h]) for h in HZ]}

if __name__ == "__main__":
    out = {}
    import modelo_cascada as mc
    r = json.load(open(mc.OUT / "resumen_cascada.json")); L1 = r["retardos"]["Yacyreta_a_Barranqueras"]; l1 = r["retardos"]["Itaipu_a_Yacyreta"]; l2 = r["retardos"]["Iguazu_a_Yacyreta"]
    d = mc.datos(); p1 = mc.ajustar1(d, mc.CAL[1], L1); p2 = mc.ajustar2(d, mc.CAL[1], l1, l2)
    v = (d.index >= mc.VAL[0]) & (d.index <= mc.VAL[1])
    idx = np.where(v & d.H.notna().values)[0]; idx = idx[(idx >= 80) & (idx < len(d) - 31)]
    out["general"] = resumen(pron(d, p1, p2, idx, mc.h1, mc.y2, L1, l1, l2), "general")
    import analisis_el_nino as an
    d = an.datos(); ep = an.episodios(d, 3); en = ep.notna().values
    cal = (d.index >= "2006-01-01") & d.H.notna() & d.QY.notna(); E = {h: [] for h in HZ}
    for e in ep.dropna().unique():
        te = (ep == e).values
        if (te & cal).sum() < 30: continue
        m = cal & en & ~te; q1 = an.fit1(d, m); q2 = an.fit2(d, m)
        idx = np.where(te & cal & d.H.notna().values)[0]; idx = idx[(idx >= 80) & (idx < len(d) - 31)]
        for h, x in pron(d, q1, q2, idx, an.h1, an.y2, an.L1, an.l1, an.l2).items(): E[h] += x
    out["el_nino"] = resumen(E, "El Niño")
    json.dump(out, open(B / "cascada/resultados/bandas_30_dias.json", "w"), indent=1)
    # las bandas suavizadas a 30 días pasan a los parámetros que usan el servidor y los simuladores
    for clave, f in [("general", B / "cascada/resultados/parametros_M5_simulador.json"), ("el_nino", B / "el_nino/resultados/parametros_M5_El_Nino.json")]:
        P = json.load(open(f)); P["BP05"], P["BP95"] = out[clave]["BP05"], out[clave]["BP95"]
        P["bandas"] = "1–30 días, percentiles 5–95 suavizados (cascada/bandas_30_dias.py)"
        json.dump(P, open(f, "w"), indent=1)
