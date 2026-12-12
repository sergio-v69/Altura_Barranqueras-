"""
Modelo de altura del río Paraná en Barranqueras (Chaco) a partir de los caudales
de Itaipú, del río Iguazú y del río Paraguay.

Reproducible: lee datos/serie_integrada_diaria_2000_2026.csv y escribe
resultados/ y figuras/.

Fuentes de datos (ver README.md):
  - ONS Brasil, Dados Hidráulicos por Reservatório (diario): Itaipú defluente,
    Salto Caxias defluente.
  - INA, sistema de alerta (a5), series PNA: alturas Barranqueras, Corrientes,
    Puerto Pilcomayo, Formosa; caudales Andresito (Iguazú), Yacyretá, Pilcomayo.

Estructura del modelo híbrido (M1):
  I(t)  = Q_Itaipu(t - tI) + lam * Q_Iguazu(t - tG)            [aporte Alto Paraná]
  O(t)  = Muskingum(I; K, X)                                    [tránsito/atenuación]
  Qt(t) = O(t) + mu * Q_Paraguay(t - tP) + q0                   [caudal total equivalente]
  H(t)  = a + b * ln(Qt/10000)                                  [curva H-Q en Barranqueras]
Corrección operativa (M3): H_pron(t+h) = H_obs(t) + g_h * [H_M1(t+h) - H_M1(t)] + r_h
"""
from pathlib import Path
import itertools, json
import numpy as np
import pandas as pd
from scipy.optimize import least_squares
from scipy.signal import lfilter
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE = Path(__file__).resolve().parent
DAT = BASE / "datos" / "serie_integrada_diaria_2000_2026.csv"
OUT = BASE / "resultados"; FIG = BASE / "figuras"
OUT.mkdir(exist_ok=True); FIG.mkdir(exist_ok=True)

CAL = ("2006-01-01", "2018-12-31")      # calibración
VAL = ("2019-01-01", "2026-12-31")      # validación independiente
REGIMEN = [(-9, 2.0, "Aguas bajas (<2,0 m)"), (2.0, 4.5, "Aguas medias (2,0–4,5 m)"),
           (4.5, 6.0, "Crecida moderada (4,5–6,0 m)"), (6.0, 99, "Crecida importante (≥6,0 m, alerta)")]

# Paleta (dataviz reference palette, slots 1-3 + neutros)
C1, C2, C3 = "#2a78d6", "#eb6834", "#1baf7a"
INK, INK2, GRID = "#0b0b0b", "#52514e", "#e4e3df"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": INK2,
                     "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
                     "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "lines.linewidth": 1.4, "figure.dpi": 130})
FUENTE = "Fuente: ONS (Itaipú, Salto Caxias); INA–a5 / PNA (Andresito, Pilcomayo, Barranqueras)."


# Reporte diario INA 02/10/2026 (provisorio): https://alerta.ina.gob.ar/a5/diario/pdf/reporte_diario_2026-10-02.pdf
PROVISORIOS = [("2026-10-02", "H", 4.07), ("2026-10-02", "Q_Iguazu", 7387.0)]

def _rampa(col, desde, hasta, dias):
    def f(dd, t0):
        idx = dd.index[dd.index > t0]
        v = np.interp(np.arange(1, len(idx) + 1), [0, dias], [desde, hasta])
        dd.loc[idx, col] = v
    return f


def _const(col, val, desde_obs=True):
    def f(dd, t0):
        last = dd.index[~dd[col + "_persistido"]][-1]
        dd.loc[dd.index > last, col] = val
    return f


TRAYECTORIAS = {
    "Persistencia de caudales (m)": lambda dd, t0: None,
    "Recesión del Iguazú a 3.000 m3/s en 5 días (m)": _rampa("Q_Iguazu", 7387, 3000, 5),
    "Itaipú 14.300 m3/s informado por INA (m)": _const("Q_Itaipu", 14300),
}


def ESCENARIOS(qi0, qg0, qp0):
    """Escenarios de caudales sostenidos. Los valores no observados son hipotéticos y se rotulan como tales."""
    return [("A. Persistencia (últimos datos observados)", qi0, qg0, qp0),
            ("B. Itaipú 14.300 m3/s (valor informado por INA 02/10)", 14300, qg0, qp0),
            ("C. Hipotético: Itaipú 17.000 + Iguazú 10.000 (lluvias 3–5/10)", 17000, 10000, qp0),
            ("D. Hipotético: Itaipú 20.000 (umbral alerta) + Iguazú 12.000 + Paraguay +1.000", 20000, 12000, qp0 + 1000)]

# ---------------------------------------------------------------- datos
def cargar():
    d = pd.read_csv(DAT, parse_dates=["fecha"], index_col="fecha").asfreq("D")
    # Iguazú: Andresito (INA/PNA); huecos rellenados con Salto Caxias (ONS) desplazado 1 día y escalado
    m = d[["Q_Andresito", "Q_SaltoCaxias_def"]].copy()
    m["cax1"] = m.Q_SaltoCaxias_def.shift(1)
    ok = m.dropna()
    k = float((ok.Q_Andresito * ok.cax1).sum() / (ok.cax1 ** 2).sum())
    d["Q_Iguazu"] = d.Q_Andresito.fillna(k * m.cax1)
    d["Q_Iguazu_relleno"] = d.Q_Andresito.isna() & d.Q_Iguazu.notna()
    d["Q_Paraguay"] = d.Q_Pilcomayo.interpolate(limit=5)
    d["Q_Itaipu"] = d.Q_Itaipu_def
    d["H"] = d.H_Barranqueras.copy()
    # Datos provisorios del reporte diario INA del 02/10/2026 (aún no consolidados como media diaria)
    for f, col, val in PROVISORIOS:
        d.loc[pd.Timestamp(f), col] = val
    d = d.asfreq("D")
    # Extensión futura: insumos aguas arriba mantenidos constantes (persistencia) para pronóstico
    fin = d.H.last_valid_index() + pd.Timedelta(days=10)
    d = d.reindex(pd.date_range(d.index[0], fin, freq="D"))
    for col in ["Q_Itaipu", "Q_Iguazu", "Q_Paraguay"]:
        last = d[col].last_valid_index()
        d.loc[last:, col] = d.loc[last:, col].ffill()
        d[col + "_persistido"] = d.index > last
    return d, k


# ---------------------------------------------------------------- correlación cruzada
def xcorr(x, y, maxlag=20):
    dx, dy = x.diff(), y.diff()
    return pd.Series({L: dx.shift(L).corr(dy) for L in range(maxlag + 1)})


# ---------------------------------------------------------------- M1 híbrido
def muskingum(I, K, X, dt=1.0):
    den = K - K * X + 0.5 * dt
    c0 = (-K * X + 0.5 * dt) / den; c1 = (K * X + 0.5 * dt) / den; c2 = (K - K * X - 0.5 * dt) / den
    I = np.asarray(I, float)
    O = lfilter([c0, c1], [1, -c2], I - I[0]) + I[0]   # arranque en régimen permanente
    return O


def m1_qt(p, d, lags):
    lam, mu, q0, K, X = p[:5]
    tI, tG, tP = lags
    I = (d.Q_Itaipu.shift(tI) + lam * d.Q_Iguazu.shift(tG)).interpolate(limit=3).bfill().ffill()
    O = muskingum(I.values, K, X)
    return pd.Series(O, d.index) + mu * d.Q_Paraguay.shift(tP) + q0


def m1_h(p, d, lags):
    a, b = p[5:]
    qt = m1_qt(p, d, lags).clip(lower=1000)
    return a + b * np.log(qt / 1e4)


P0 = [1.0, 1.0, 0.0, 2.0, 0.2, 3.0, 3.0]
LB = [0.3, 0.2, -8000, 0.6, 0.0, -5, 0.5]
UB = [2.5, 3.0, 8000, 15, 0.49, 10, 10]


def ajustar_m1(d, lags, periodo=None):
    periodo = periodo or CAL
    cal = (d.index >= periodo[0]) & (d.index <= periodo[1])
    def res(p):
        r = (m1_h(p, d, lags) - d.H)[cal]
        return r.dropna().values
    s = least_squares(res, P0, bounds=(LB, UB), loss="soft_l1", f_scale=0.3, max_nfev=400)
    return s.x


# ---------------------------------------------------------------- M2 retardos distribuidos (OLS)
def m2_design(d):
    X = pd.DataFrame(index=d.index)
    for j in range(0, 11):
        X[f"I_{j}"] = np.sqrt(d.Q_Itaipu.shift(j))
        X[f"G_{j}"] = np.sqrt(d.Q_Iguazu.shift(j))
    for j in range(0, 6):
        X[f"P_{j}"] = np.sqrt(d.Q_Paraguay.shift(j))
    X["cte"] = 1.0
    return X


def ajustar_m2(d):
    X = m2_design(d); y = d.H
    cal = (d.index >= CAL[0]) & (d.index <= CAL[1])
    ok = cal & X.notna().all(1) & y.notna()
    beta, *_ = np.linalg.lstsq(X[ok].values, y[ok].values, rcond=None)
    return pd.Series(beta, X.columns), X @ beta


# ---------------------------------------------------------------- métricas
def metricas(o, s):
    ok = o.notna() & s.notna(); o, s = o[ok], s[ok]
    e = s - o
    return {"n": int(len(o)), "R2": float(np.corrcoef(o, s)[0, 1] ** 2),
            "NSE": float(1 - (e ** 2).sum() / ((o - o.mean()) ** 2).sum()),
            "RMSE_m": float(np.sqrt((e ** 2).mean())), "MAE_m": float(e.abs().mean()),
            "sesgo_m": float(e.mean()), "error_max_m": float(e.abs().max()),
            "P05_m": float(e.quantile(.05)), "P95_m": float(e.quantile(.95))}


def por_regimen(o, s):
    filas = []
    for lo, hi, nom in REGIMEN:
        m = (o >= lo) & (o < hi)
        if m.sum() > 30:
            filas.append({"regimen": nom, **metricas(o[m], s[m])})
    return pd.DataFrame(filas)


# ---------------------------------------------------------------- main
def main():
    d, k_cax = cargar()
    log = {"k_SaltoCaxias_a_Andresito": k_cax}

    # 1. retardos
    per = slice("2006", "2026")
    xc = {"Itaipú → H Barranqueras": xcorr(d.Q_Itaipu[per], d.H[per]),
          "Iguazú (Andresito) → H Barranqueras": xcorr(d.Q_Iguazu[per], d.H[per]),
          "Paraguay (Pto. Pilcomayo) → H Barranqueras": xcorr(d.Q_Paraguay[per], d.H[per]),
          "Itaipú → Yacyretá afluente": xcorr(d.Q_Itaipu[per], d.Q_Yacyreta_af[per]),
          "Yacyretá efluente → H Barranqueras": xcorr(d.Q_Yacyreta_ef[per], d.H[per])}
    lags_xc = {k: int(v.idxmax()) for k, v in xc.items()}
    log["retardos_correlacion_cruzada_dias"] = lags_xc
    pd.DataFrame(xc).to_csv(OUT / "correlacion_cruzada.csv", index_label="retardo_dias")

    # 2. M1: búsqueda de retardos + calibración
    best = None
    for tI, tG, tP in itertools.product(range(1, 6), range(1, 6), range(0, 4)):
        p = ajustar_m1(d, (tI, tG, tP))
        h = m1_h(p, d, (tI, tG, tP))
        r = metricas(d.H[CAL[0]:CAL[1]], h[CAL[0]:CAL[1]])["RMSE_m"]
        if best is None or r < best[0]:
            best = (r, (tI, tG, tP), p)
    _, lags, p = best
    d["H_M1"] = m1_h(p, d, lags); d["Qt_M1"] = m1_qt(p, d, lags)
    nombres = ["lambda_Iguazu", "mu_Paraguay", "q0_m3s", "K_Muskingum_d", "X_Muskingum", "a_m", "b_m"]
    log["M1_parametros"] = dict(zip(nombres, map(float, p)))
    log["M1_retardos_dias"] = {"Itaipu": lags[0], "Iguazu": lags[1], "Paraguay": lags[2]}

    # 3. M2
    beta, d["H_M2"] = ajustar_m2(d)
    beta.to_csv(OUT / "M2_coeficientes.csv", header=["coef"])

    # 4. métricas
    rows = []
    for mod in ["H_M1", "H_M2"]:
        for nom, (a, b) in {"calibración 2006–2018": CAL, "validación 2019–2026": VAL}.items():
            rows.append({"modelo": mod, "periodo": nom, **metricas(d.H[a:b], d[mod][a:b])})
    met = pd.DataFrame(rows); met.to_csv(OUT / "metricas_M1_M2.csv", index=False)
    reg = por_regimen(d.H[VAL[0]:VAL[1]], d.H_M1[VAL[0]:VAL[1]]); reg.to_csv(OUT / "metricas_M1_por_regimen_validacion.csv", index=False)

    # 5. M3 pronóstico operativo con actualización de estado (h = 1..7 días)
    # Los insumos aguas arriba se usan hasta t; para t+h > retardo se mantienen constantes (persistencia del insumo).
    fh = []; m3par = {}
    for h in range(1, 8):
        dH_mod = d.H_M1.shift(-h) - d.H_M1
        if h > min(lags[:2]):
            # Sin pronóstico de insumos: el modelo solo "ve" hasta min(lags) días; el resto, persistencia del caudal
            dH_mod = d.H_M1.shift(-min(lags[:2])) - d.H_M1
        y = d.H.shift(-h) - d.H
        cal = (d.index >= CAL[0]) & (d.index <= CAL[1]) & y.notna() & dH_mod.notna()
        A = np.c_[dH_mod[cal], np.ones(cal.sum())]
        g, r0 = np.linalg.lstsq(A, y[cal], rcond=None)[0]
        pr = d.H + g * dH_mod + r0
        val = slice(*VAL)
        mm = metricas(d.H.shift(-h)[val], pr[val]); mp = metricas(d.H.shift(-h)[val], d.H[val])
        fh.append({"horizonte_dias": h, "RMSE_M3_m": mm["RMSE_m"], "RMSE_persistencia_m": mp["RMSE_m"],
                   "NSE_M3": mm["NSE"], "P05_m": mm["P05_m"], "P95_m": mm["P95_m"],
                   "mejora_vs_persistencia_%": 100 * (1 - mm["RMSE_m"] / mp["RMSE_m"])})
        m3par[h] = (float(g), float(r0))
    fh = pd.DataFrame(fh); fh.to_csv(OUT / "M3_pronostico_por_horizonte.csv", index=False)
    log["M3_g_r_por_horizonte"] = m3par

    # 5b. validación de crecidas: recalibrar excluyendo jul-2015 a jun-2016 y simular ese bloque
    blk = (d.index >= "2015-07-01") & (d.index <= "2016-06-30")
    Hsave = d.H.copy(); d.loc[blk, "H"] = np.nan
    p_x = ajustar_m1(d, lags, ("2006-01-01", "2026-12-31"))
    d["H"] = Hsave
    hx = m1_h(p_x, d, lags)
    crec = {"bloque": "crecida El Niño 2015–16 (jul-2015 a jun-2016)", **metricas(d.H[blk], hx[blk]),
            "pico_obs_m": float(d.H[blk].max()), "pico_mod_m": float(hx[blk].max()),
            "fecha_pico_obs": str(d.H[blk].idxmax().date()), "fecha_pico_mod": str(hx[blk].idxmax().date())}
    pd.DataFrame([crec]).to_csv(OUT / "validacion_crecida_2015_16.csv", index=False)
    d["H_M1_xval1516"] = hx
    log["validacion_crecida_2015_16"] = crec

    # 6. sensibilidad: dH/dQ de cada fuente en distintos estados (derivada de la curva)
    a, b = p[5:]; lam, mu = p[0], p[1]
    sens = []
    for H0 in [1.5, 3.0, 4.5, 6.0, 7.5]:
        Qt0 = 1e4 * np.exp((H0 - a) / b)
        dHdQ = b / Qt0  # m por m3/s
        sens.append({"H_Barranqueras_m": H0, "Qt_equivalente_m3s": Qt0,
                     "cm_por_1000m3s_Itaipu": 100 * 1000 * dHdQ,
                     "cm_por_1000m3s_Iguazu": 100 * 1000 * dHdQ * lam,
                     "cm_por_1000m3s_Paraguay": 100 * 1000 * dHdQ * mu})
    sens = pd.DataFrame(sens); sens.to_csv(OUT / "sensibilidad.csv", index=False)

    # 7. pronóstico actual: trayectoria del modelo M1 con caudales futuros según escenario,
    #    corregida por el error de estado del día t0; banda empírica del M3 por horizonte.
    t0 = d.H.last_valid_index()
    tq = d.index[~d.Q_Itaipu_persistido & d.Q_Itaipu.notna()][-1]
    corr = float(d.H[t0] - d.H_M1[t0])
    fut = pd.date_range(t0 + pd.Timedelta(days=1), periods=10, freq="D")
    tray = {}
    for nom, mod in TRAYECTORIAS.items():
        dd = d.copy(); mod(dd, t0)
        tray[nom] = (m1_h(p, dd, lags) + corr).reindex(fut)
    band = fh.set_index("horizonte_dias")
    hoy = pd.DataFrame({"fecha": fut.date, "horizonte_dias": range(1, 11)})
    for nom, ser in tray.items():
        hoy[nom] = ser.values
    base = list(TRAYECTORIAS)[0]
    hh = np.minimum(hoy.horizonte_dias, 7)
    hoy["banda_P05_m"] = hoy[base] + band.loc[hh, "P05_m"].values
    hoy["banda_P95_m"] = hoy[base] + band.loc[hh, "P95_m"].values
    hoy.to_csv(OUT / "pronostico_actual.csv", index=False)
    log["pronostico_base"] = {"ultima_H_obs": str(t0.date()), "H_obs_m": float(d.H[t0]),
                              "ultimo_Q_Itaipu": str(tq.date())}
    # 8. escenarios de equilibrio (nivel al que tiende Barranqueras si los caudales se sostienen ~2 semanas)
    a_, b_ = p[5:]; lam_, mu_, q0_ = p[0], p[1], p[2]
    qp = float(d.Q_Paraguay[t0])
    esc = []
    for nom, qi, qg, qpar in ESCENARIOS(float(d.Q_Itaipu[tq]), float(d.Q_Iguazu[t0]), qp):
        qt = qi + lam_ * qg + mu_ * qpar + q0_
        he = a_ + b_ * np.log(qt / 1e4)
        esc.append({"escenario": nom, "Q_Itaipu": qi, "Q_Iguazu": qg, "Q_Paraguay": qpar,
                    "Qt_equivalente": qt, "H_equilibrio_modelo_m": he, "H_equilibrio_corregida_m": he + corr})
    esc = pd.DataFrame(esc); esc.to_csv(OUT / "escenarios_equilibrio.csv", index=False)
    log["correccion_estado_actual_m"] = corr
    d.to_csv(OUT / "serie_con_modelos.csv", index_label="fecha")
    json.dump(log, open(OUT / "parametros.json", "w"), indent=2, ensure_ascii=False)

    figuras(d, xc, lags, met, reg, fh, sens, hoy, t0)
    return log, met, reg, fh, sens, hoy


# ---------------------------------------------------------------- figuras
def pie(fig, txt):
    fig.text(0.01, 0.005, txt, fontsize=7, color=INK2, ha="left", va="bottom")


def figuras(d, xc, lags, met, reg, fh, sens, hoy, t0):
    # F1 series
    fig, ax = plt.subplots(2, 1, figsize=(10, 6), sharex=True, gridspec_kw={"height_ratios": [1.3, 1]})
    s = d["2006":]
    ax[0].plot(s.index, s.Q_Itaipu / 1e3, color=C1, lw=0.9, label="Itaipú defluente (ONS)")
    ax[0].plot(s.index, s.Q_Iguazu / 1e3, color=C2, lw=0.9, label="Iguazú en Andresito (INA/PNA)")
    ax[0].plot(s.index, s.Q_Paraguay / 1e3, color=C3, lw=0.9, label="Paraguay en Pto. Pilcomayo (INA/PNA)")
    ax[0].set_ylabel("Caudal (miles de m³/s)"); ax[0].legend(frameon=False, ncol=3, loc="upper left", fontsize=8)
    ax[1].plot(s.index, s.H, color=INK, lw=0.9, label="H Barranqueras")
    ax[1].axhline(6.0, color=C2, lw=1, ls="--"); ax[1].text(s.index[5], 5.6, "alerta 6,00 m", color=INK2, fontsize=8)
    ax[1].axhline(6.5, color="#e34948", lw=1, ls="--"); ax[1].text(s.index[5], 6.6, "evacuación 6,50 m", color=INK2, fontsize=8)
    for fch, txt in [("2016-01-09", "crecida 2015-16"), ("2023-11-20", "crecida 2023")]:
        f = pd.Timestamp(fch); ax[1].annotate(txt, (f, d.H.get(f, np.nan)), xytext=(-60, -4), textcoords="offset points", fontsize=7, color=INK2, ha="center", arrowprops=dict(arrowstyle="-", color=INK2, lw=0.5))
    f = pd.Timestamp("2021-08-15"); ax[1].annotate("bajante 2019–22", (f, 0.6), xytext=(0, -2), textcoords="offset points", fontsize=7, color=INK2, ha="center", va="top")
    ax[1].set_ylabel("Altura (m, escala PNA)")
    fig.suptitle("Figura 1 — Caudales de entrada y altura del Paraná en Barranqueras, 2006–2026", x=0.01, ha="left", fontsize=11)
    pie(fig, FUENTE); fig.tight_layout(rect=(0, 0.02, 1, 1)); fig.savefig(FIG / "F01_series_temporales.png"); plt.close(fig)

    # F2 correlación cruzada
    fig, ax = plt.subplots(figsize=(8, 4))
    for (k, v), col in zip(list(xc.items())[:3], [C1, C2, C3]):
        ax.plot(v.index, v.values, color=col, marker="o", ms=3, label=f"{k} (máx. {int(v.idxmax())} d)")
    ax.set_xlabel("Retardo (días)"); ax.set_ylabel("Correlación de las variaciones diarias")
    ax.legend(frameon=False, fontsize=8)
    fig.suptitle("Figura 2 — Correlación cruzada: respuesta de Barranqueras a cada fuente (2006–2026)", x=0.01, ha="left", fontsize=11)
    pie(fig, FUENTE + " Series diferenciadas (pre-blanqueo simple)."); fig.tight_layout(rect=(0, 0.03, 1, 1)); fig.savefig(FIG / "F02_correlacion_cruzada.png"); plt.close(fig)

    # F3 validación dispersión
    v = d[VAL[0]:VAL[1]].dropna(subset=["H", "H_M1"])
    fig, ax = plt.subplots(figsize=(5.5, 5.5))
    ax.scatter(v.H, v.H_M1, s=6, color=C1, alpha=0.35, edgecolors="none")
    lim = [min(v.H.min(), v.H_M1.min()) - 0.2, max(v.H.max(), v.H_M1.max()) + 0.2]
    ax.plot(lim, lim, color=INK, lw=1); ax.set_xlim(lim); ax.set_ylim(lim)
    m = met[(met.modelo == "H_M1") & met.periodo.str.startswith("valid")].iloc[0]
    ax.text(0.03, 0.97, f"NSE = {m.NSE:.2f}\nRMSE = {m.RMSE_m:.2f} m\nsesgo = {m.sesgo_m:+.2f} m\nn = {m.n}", transform=ax.transAxes, va="top", fontsize=9)
    ax.set_xlabel("H observada (m)"); ax.set_ylabel("H modelada M1 (m)")
    fig.suptitle("Figura 3 — Validación 2019–2026: observada vs. modelada (línea 1:1)", x=0.01, ha="left", fontsize=10)
    pie(fig, FUENTE); fig.tight_layout(rect=(0, 0.03, 1, 1)); fig.savefig(FIG / "F03_validacion_1a1.png"); plt.close(fig)

    # F4 validación serie con banda
    fig, ax = plt.subplots(figsize=(10, 4))
    lo, hi = m.P05_m, m.P95_m
    ax.fill_between(v.index, v.H_M1 - hi, v.H_M1 - lo, color=C1, alpha=0.15, lw=0, label="banda 90 % (residuos)")
    ax.plot(v.index, v.H, color=INK, lw=1, label="observada")
    ax.plot(v.index, v.H_M1, color=C1, lw=1.2, label="modelo M1")
    ax.set_ylabel("Altura (m)"); ax.legend(frameon=False, ncol=3, fontsize=8, loc="upper right")
    fig.suptitle("Figura 4 — Validación independiente 2019–2026 (simulación continua, sin datos de Barranqueras)", x=0.01, ha="left", fontsize=10)
    pie(fig, FUENTE); fig.tight_layout(rect=(0, 0.03, 1, 1)); fig.savefig(FIG / "F04_validacion_serie.png"); plt.close(fig)

    # F5 horizonte
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(fh.horizonte_dias, fh.RMSE_M3_m * 100, color=C1, marker="o", label="M3 (modelo + actualización)")
    ax.plot(fh.horizonte_dias, fh.RMSE_persistencia_m * 100, color=C2, marker="o", label="persistencia (H de hoy)")
    ax.axvline(min(lags[:2]) + 0.5, color=INK2, lw=0.8, ls=":")
    ax.text(min(lags[:2]) + 0.6, ax.get_ylim()[1] * 0.9, "más allá: insumos\nsin pronóstico", fontsize=7, color=INK2)
    ax.set_xlabel("Horizonte (días)"); ax.set_ylabel("RMSE (cm)"); ax.legend(frameon=False, fontsize=8)
    fig.suptitle("Figura 5 — Error de pronóstico según horizonte (validación 2019–2026)", x=0.01, ha="left", fontsize=10)
    pie(fig, FUENTE); fig.tight_layout(rect=(0, 0.03, 1, 1)); fig.savefig(FIG / "F05_error_por_horizonte.png"); plt.close(fig)

    # F6 sensibilidad
    fig, ax = plt.subplots(figsize=(7, 4))
    x = np.arange(len(sens)); w = 0.26
    for i, (col, c, lab) in enumerate([("cm_por_1000m3s_Itaipu", C1, "Itaipú"), ("cm_por_1000m3s_Iguazu", C2, "Iguazú"), ("cm_por_1000m3s_Paraguay", C3, "Paraguay")]):
        ax.bar(x + (i - 1) * w, sens[col], width=w - 0.02, color=c, label=lab)
    ax.set_xticks(x, [f"{h:.1f} m" for h in sens.H_Barranqueras_m]); ax.set_xlabel("Altura de partida en Barranqueras")
    ax.set_ylabel("Ascenso por +1.000 m³/s (cm)"); ax.legend(frameon=False, fontsize=8, loc="upper right", bbox_to_anchor=(1, 1))
    ax.set_xlim(-0.6, len(sens) - 0.4)
    fig.suptitle("Figura 6 — Sensibilidad: ascenso en Barranqueras por cada 1.000 m³/s adicionales", x=0.01, ha="left", fontsize=10)
    pie(fig, FUENTE + " Derivada de la curva H–Qt calibrada (M1)."); fig.tight_layout(rect=(0, 0.03, 1, 1)); fig.savefig(FIG / "F06_sensibilidad.png"); plt.close(fig)

    # F7 pronóstico actual
    r = d[t0 - pd.Timedelta(days=45):t0]
    fig, ax = plt.subplots(figsize=(9, 4.2))
    ax.plot(r.index, r.H, color=INK, lw=1.3, label="observada (PNA)")
    ff = pd.to_datetime(hoy.fecha)
    cols = [c for c in hoy.columns if c.endswith("(m)")]
    ax.fill_between(ff, hoy.banda_P05_m, hoy.banda_P95_m, color=C1, alpha=0.15, lw=0, label="banda 90 % (persistencia)")
    for c, col in zip(cols, [C1, C3, C2]):
        ax.plot(ff, hoy[c], color=col, marker="o", ms=3, label=c.replace(" (m)", ""))
        ax.annotate(f"{hoy[c].iloc[-1]:.2f}", (ff.iloc[-1], hoy[c].iloc[-1]), xytext=(4, 0), textcoords="offset points", fontsize=7, color=INK, va="center")
    ax.axhline(6.0, color="#e34948", lw=1, ls="--"); ax.text(r.index[len(r) // 2], 6.05, "alerta 6,00 m", fontsize=7, color=INK2)
    ax.set_ylim(top=6.4); ax.set_ylabel("Altura (m)"); ax.legend(frameon=False, fontsize=7, loc="center left", bbox_to_anchor=(0, 0.62))
    fig.suptitle(f"Figura 7 — Pronóstico a 10 días para Barranqueras desde {t0.date():%d/%m/%Y}", x=0.01, ha="left", fontsize=10)
    pie(fig, FUENTE + " Caudales futuros según escenario (no hay pronóstico oficial de insumos).")
    fig.tight_layout(rect=(0, 0.03, 1, 1)); fig.savefig(FIG / "F07_pronostico_actual.png"); plt.close(fig)


if __name__ == "__main__":
    log, met, reg, fh, sens, hoy = main()
    pd.set_option("display.width", 200)
    print(json.dumps(log, indent=1, ensure_ascii=False, default=str))
    print(met.round(3)); print(reg.round(3)); print(fh.round(3)); print(sens.round(2)); print(hoy.round(2))
