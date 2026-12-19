"""Estudio de los caudales recientes (últimos 3 meses, con 6 meses de contexto) y sus valores más recurrentes.
Uso: python analisis/caudales_recurrentes.py  → analisis/caudales_recurrentes.json"""
import json, sqlite3, sys
from pathlib import Path
import numpy as np, pandas as pd
RAIZ = Path(__file__).resolve().parents[1]
VARS = {"Q_Yacyreta_ef": ("Yacyretá (efluente)", 100), "Q_Pilcomayo": ("Paraguay (Pto. Pilcomayo)", 50),
        "Q_Itaipu_def": ("Itaipú (descarga)", 100), "Q_Andresito": ("Iguazú (Andresito)", 100),
        "Q_Corrientes": ("Paraná en Corrientes", 100)}

def kde_modas(x, n_mod=3):
    """Picos de una estimación de densidad (núcleo gaussiano, ancho de Silverman): valores más recurrentes."""
    x = np.asarray(x, float); x = x[~np.isnan(x)]
    if len(x) < 5: return []
    h = 0.9 * min(x.std(), (np.percentile(x, 75) - np.percentile(x, 25)) / 1.34) * len(x) ** -0.2 or x.std() * 0.3
    g = np.linspace(x.min(), x.max(), 600)
    dens = np.exp(-0.5 * ((g[:, None] - x[None, :]) / h) ** 2).sum(1) / (len(x) * h * np.sqrt(2 * np.pi))
    pk = [i for i in range(len(g)) if (i == 0 or dens[i] >= dens[i - 1]) and (i == len(g) - 1 or dens[i] > dens[i + 1])]
    pk = sorted(pk, key=lambda i: -dens[i])
    out = []
    for i in pk:   # proporción de días a ±h del pico, para saber cuán "recurrente" es
        share = float(((x > g[i] - h) & (x < g[i] + h)).mean())
        if share >= 0.10: out.append({"valor": float(g[i]), "dias_pct": round(100 * share)})
    return out[:n_mod]

def recurrentes(df, col, paso, dias=92):
    s = df[col].dropna(); s = s[s.index > s.index.max() - pd.Timedelta(days=dias)]
    if len(s) < 20: return None
    r = lambda v: int(round(v / paso) * paso)
    p = {k: r(np.percentile(s, q)) for k, q in [("p10", 10), ("p25", 25), ("p50", 50), ("p75", 75), ("p90", 90)]}
    mod = kde_modas(s.values)
    return {"desde": s.index.min().date().isoformat(), "hasta": s.index.max().date().isoformat(), "n": int(len(s)),
            **p, "min": r(s.min()), "max": r(s.max()), "media": r(s.mean()), "ultimo": r(s.iloc[-1]),
            "modas": [{"valor": r(m["valor"]), "dias_pct": m["dias_pct"]} for m in mod]}

def leer(desde="2026-01-01"):
    c = sqlite3.connect(RAIZ / "datos" / "barranqueras.db")
    cols = ["H_Barranqueras"] + list(VARS)
    return pd.read_sql(f'SELECT fecha,{",".join(cols)} FROM serie WHERE fecha>=? ORDER BY fecha', c, params=(desde,),
                       parse_dates=["fecha"]).set_index("fecha")

def rachas(s, tol=0.05):
    """Días seguidos en que el caudal se mantiene dentro de ±tol del valor de inicio de la racha."""
    out, ini, v0 = [], 0, s.iloc[0]
    for i, v in enumerate(s.values[1:], 1):
        if abs(v - v0) > tol * v0:
            out.append(i - ini); ini, v0 = i, v
    out.append(len(s) - ini); return out

def rampas(s, umbral=0.10, paso=0.02):
    """Duración (días) de los cambios sostenidos: tramos de subida o bajada diaria > paso que acumulan > umbral."""
    d = s.pct_change().fillna(0).values; out = []; i = 0
    while i < len(d):
        sg = np.sign(d[i]) if abs(d[i]) > paso else 0
        if sg == 0: i += 1; continue
        j = i
        while j + 1 < len(d) and np.sign(d[j + 1]) == sg and abs(d[j + 1]) > paso / 2: j += 1
        tot = s.iloc[j] / s.iloc[i - 1] - 1 if i > 0 else 0
        if abs(tot) > umbral: out.append({"desde": s.index[i - 1].date().isoformat(), "dias": j - i + 1, "cambio_pct": round(100 * tot)})
        i = j + 1
    return out

if __name__ == "__main__":
    df = leer(); fin = df.index.max(); res = {"generado": fin.date().isoformat(), "variables": {}}
    for col, (nom, paso) in VARS.items():
        s = df[col].dropna(); s3 = s[s.index > s.index.max() - pd.Timedelta(days=92)]; s6 = s[s.index > s.index.max() - pd.Timedelta(days=183)]
        mes = s3.resample("MS").agg(["mean", "min", "max", "count"]).round(0)
        dlt = s3.diff().dropna(); rel = s3.pct_change().dropna() * 100
        sem = s3.groupby(s3.index.dayofweek).mean(); sem = (sem / s3.mean() - 1) * 100
        lagc = {}
        if col != "Q_Corrientes":
            h = df["H_Barranqueras"].diff()
            for L in range(0, 13):
                lagc[L] = round(float(s3.diff().corr(h.shift(-L).reindex(s3.index))), 2)
        res["variables"][col] = {
            "nombre": nom, "rec_3m": recurrentes(df, col, paso, 92), "rec_6m": recurrentes(df, col, paso, 183),
            "mensual": {k.strftime("%Y-%m"): {kk: float(vv) for kk, vv in r.items()} for k, r in mes.iterrows()},
            "tendencia_m3s_dia": round(float(np.polyfit(np.arange(len(s3)), s3.values, 1)[0]), 1),
            "cambio_diario": {"mediana_abs": round(float(dlt.abs().median())), "p90_abs": round(float(dlt.abs().quantile(.9))),
                              "mediana_pct": round(float(rel.abs().median()), 1), "p90_pct": round(float(rel.abs().quantile(.9)), 1),
                              "max_sube": round(float(dlt.max())), "max_baja": round(float(dlt.min()))},
            "semana_pct": {["lun", "mar", "mié", "jue", "vie", "sáb", "dom"][k]: round(float(v), 1) for k, v in sem.items()},
            "rachas_5pct": {"mediana": float(np.median(rachas(s3))), "p75": float(np.percentile(rachas(s3), 75)), "max": int(max(rachas(s3)))},
            "rampas": rampas(s3), "corr_retardo_dH": lagc,
            "serie_3m": [[d.date().isoformat(), float(v)] for d, v in s3.items()],
        }
    h3 = df["H_Barranqueras"].dropna(); h3 = h3[h3.index > fin - pd.Timedelta(days=92)]
    res["barranqueras"] = {"serie_3m": [[d.date().isoformat(), float(v)] for d, v in h3.items()], "min": float(h3.min()), "max": float(h3.max())}
    pc = df[["Q_Yacyreta_ef", "Q_Pilcomayo"]].dropna(); pc = pc[pc.index > fin - pd.Timedelta(days=92)]
    res["paraguay_aporte_pct"] = round(float((pc.Q_Pilcomayo / pc.sum(axis=1)).mean() * 100), 1)
    out = RAIZ / "analisis" / "caudales_recurrentes.json"
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8"); print("→", out)
    for col, v in res["variables"].items():
        r = v["rec_3m"]; print(f"\n{v['nombre']}: {r['desde']}–{r['hasta']} n={r['n']} min {r['min']} p10 {r['p10']} p25 {r['p25']} p50 {r['p50']} p75 {r['p75']} p90 {r['p90']} max {r['max']} último {r['ultimo']}")
        print("  modas:", r["modas"], "| 6m modas:", v["rec_6m"]["modas"])
        print("  tendencia", v["tendencia_m3s_dia"], "m³/s/día · cambio diario", v["cambio_diario"])
        print("  semana %", v["semana_pct"]); print("  rachas ±5%", v["rachas_5pct"]); print("  rampas", v["rampas"])
        if v["corr_retardo_dH"]: print("  corr ΔQ→ΔH(t+L)", v["corr_retardo_dH"])
        print("  mensual", {k: (m["mean"], m["min"], m["max"]) for k, m in v["mensual"].items()})
    print("\naporte Paraguay %", res["paraguay_aporte_pct"])

def equilibrios(res):
    """Altura de equilibrio en Barranqueras (modelo M5) para combinaciones de caudales recurrentes de Yacyretá y Paraguay."""
    import math
    sys.path.insert(0, str(RAIZ / "servidor")); import servidor_barranqueras as S
    api = S.datos_api(); D = api["D"]; t0 = len(D["fechas"]) - 1
    out = {}
    for nom, ruta in (("general", S.PARAM_M5), ("El Niño", S.PARAM_M5N)):
        P = json.loads(ruta.read_text(encoding="utf-8")); n1 = P["n1"]
        cur = {"it": D["QI"][t0] or D["QI"][t0 - 1], "ig": D["QG"][t0], "py": D["QP"][t0]}
        corr = S._sim_m5_constante(P, D, cur)["corr"]
        hq = lambda qy, qp: n1["a"] + n1["b"] * math.log(max(qy + n1["mu"] * qp + n1["q0"], 1000) / 1e4) + n1["c"] * qp / max(qy + n1["mu"] * qp + n1["q0"], 1000) + corr
        y, p = res["variables"]["Q_Yacyreta_ef"]["rec_3m"], res["variables"]["Q_Pilcomayo"]["rec_3m"]
        ys = {"P10": y["p10"], "más frecuente": y["modas"][0]["valor"], "mediana": y["p50"], "P90": y["p90"], "actual": y["ultimo"]}
        ps = {"P10": p["p10"], "más frecuente": p["modas"][0]["valor"], "mediana": p["p50"], "P90": p["p90"], "actual": p["ultimo"]}
        out[nom] = {"corr": round(corr, 2), "yacyreta": ys, "paraguay": ps,
                    "tabla": {ky: {kp: round(hq(vy, vp), 2) for kp, vp in ps.items()} for ky, vy in ys.items()}}
    return out

if __name__ == "__main__":
    res["equilibrios"] = equilibrios(res)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in res["equilibrios"].items():
        print("\n", k, "corr", v["corr"]); print(pd.DataFrame(v["tabla"]).T.to_string())
