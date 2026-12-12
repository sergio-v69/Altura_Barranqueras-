"""Figuras F17–F20 de la etapa de machine learning (requiere ml_barranqueras.py y ml_iter2.py ya corridos)."""
from pathlib import Path
import json
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

BASE = Path(__file__).resolve().parents[1]
R = BASE / "ml" / "resultados"; FIG = BASE / "figuras"
C1, C2, C3, C4, C5 = "#2a78d6", "#eb6834", "#1baf7a", "#4a3aa7", "#e34948"
INK, INK2, GRID = "#0b0b0b", "#52514e", "#e4e3df"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": INK2, "axes.grid": True, "grid.color": GRID,
                     "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 130})
FU = "Validación walk-forward 2019–2026: cada año se predice con modelos entrenados solo con años anteriores. Datos ONS e INA/PNA."


def pie(fig, t): fig.text(0.01, 0.005, t, fontsize=7, color=INK2)


def main():
    d = pd.read_csv(BASE / "datos" / "serie_integrada_diaria_2000_2026.csv", parse_dates=["fecha"], index_col="fecha")
    # F17 — RMSE por horizonte
    piv = pd.read_csv(R / "B_pronostico_RMSE_iter2.csv", index_col=0)
    m3 = pd.read_csv(BASE / "resultados" / "M3_pronostico_por_horizonte.csv").set_index("horizonte_dias").RMSE_M3_m
    fig, ax = plt.subplots(figsize=(8.5, 4.4))
    for col, c, lab, ls in [("Persistencia", INK2, "Persistencia (altura de hoy)", ":"), (None, C2, "M3 (ecuación M1 + corrección)", "--"),
                            ("M4", C4, "M4 (regresión con Itá Ibaté)", "--"), ("Lasso2", C3, "Ecuación dispersa (Lasso)", "-"),
                            ("LGBM2", C1, "LightGBM (machine learning)", "-")]:
        y = m3 if col is None else piv[col]
        ax.plot(y.index, y.values * 100, color=c, ls=ls, marker="o", ms=4, lw=2 if col == "LGBM2" else 1.4, label=lab)
    for h in [1, 3, 7]:
        ax.annotate(f"{piv.LGBM2[h]*100:.0f} cm", (h, piv.LGBM2[h] * 100), xytext=(14, -12), textcoords="offset points", ha="left", fontsize=8, color=C1)
    ax.set_xlabel("Horizonte de pronóstico (días)"); ax.set_ylabel("RMSE (cm)"); ax.legend(frameon=False, fontsize=8)
    fig.suptitle("Figura 17 — Error de pronóstico de la altura en Barranqueras según modelo", x=0.01, ha="left", fontsize=11)
    pie(fig, FU); fig.tight_layout(rect=(0, 0.03, 1, 0.95)); fig.savefig(FIG / "F17_ML_error_por_horizonte.png"); plt.close(fig)

    # F18 — simulación: M1 vs M1b vs híbrido
    a = pd.read_csv(R / "A2_simulacion_series.csv", parse_dates=["fecha"], index_col="fecha")
    a1 = pd.read_csv(R / "A_simulacion_series.csv", parse_dates=["fecha"], index_col="fecha")
    v = slice("2019-01-01", "2026-10-02")
    fig, ax = plt.subplots(figsize=(10, 4.2))
    ax.plot(d.H_Barranqueras[v].index, d.H_Barranqueras[v], color=INK, lw=1.1, label="Observada (PNA)")
    ax.plot(a1.M1[v].index, a1.M1[v], color=C2, lw=1, alpha=0.9, label="M1 original (RMSE 0,62 m)")
    ax.plot(a["M1b+LGBM"][v].index, a["M1b+LGBM"][v], color=C1, lw=1.3, label="M1b + LightGBM (RMSE 0,43 m)")
    ax.set_ylabel("Altura (m)"); ax.legend(frameon=False, fontsize=8, loc="upper left", ncol=3)
    fig.suptitle("Figura 18 — Simulación solo con caudales: ecuación original vs. física mejorada + machine learning", x=0.01, ha="left", fontsize=10)
    pie(fig, FU); fig.tight_layout(rect=(0, 0.03, 1, 0.95)); fig.savefig(FIG / "F18_ML_simulacion.png"); plt.close(fig)

    # F19 — pronóstico a 3 días: observado vs predicho, crecida 2023 y período reciente, con banda conformal
    p3 = pd.read_csv(R / "B2_predicciones_h3.csv", parse_dates=["fecha"], index_col="fecha")
    H = d.H_Barranqueras
    fig, axs = plt.subplots(1, 2, figsize=(11, 4), gridspec_kw={"width_ratios": [1, 1]})
    for ax, (a_, b_, tit) in zip(axs, [("2023-09-15", "2024-01-15", "Crecida oct–dic 2023"), ("2026-06-01", "2026-10-02", "Últimos 4 meses")]):
        s = slice(a_, b_)
        t = H[s].index + pd.Timedelta(days=3)
        ax.fill_between(t, (H[s] + p3.lo_c[s]).values, (H[s] + p3.hi_c[s]).values, color=C1, alpha=0.15, lw=0, label="banda 90 % (conformal)")
        ax.plot(H[s].index, H[s], color=INK, lw=1.3, label="Observada")
        ax.plot(t, (H[s] + p3.LGBM2[s]).values, color=C1, lw=1.3, label="Pronosticada 3 días antes")
        ax.axhline(6, color=C5, lw=1, ls="--")
        ax.set_title(tit, loc="left", fontsize=9); ax.set_ylabel("Altura (m)")
        ax.xaxis.set_major_locator(mdates.MonthLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    axs[0].legend(frameon=False, fontsize=7.5, loc="upper left")
    fig.suptitle("Figura 19 — Pronóstico LightGBM a 3 días: cada punto azul se emitió con datos de 3 días antes", x=0.01, ha="left", fontsize=10)
    pie(fig, FU); fig.tight_layout(rect=(0, 0.03, 1, 0.93)); fig.savefig(FIG / "F19_ML_pronostico_3dias.png"); plt.close(fig)

    # F20 — pronóstico actual
    hoy = pd.read_csv(R / "pronostico_actual_ML_iter2.csv", parse_dates=["fecha"])
    ina = pd.read_csv(BASE / "datos" / "INA_pronostico_oficial_2026-10-02.csv", comment="#", parse_dates=["fecha"])
    ib = ina[ina.estacion == "Barranqueras"]
    obs = H["2026-08-25":].dropna()
    fig, ax = plt.subplots(figsize=(9.5, 4.3))
    ax.plot(obs.index, obs, color=INK, lw=1.4, label="Observada (PNA)")
    ax.fill_between(hoy.fecha, hoy.banda90_inf_m, hoy.banda90_sup_m, color=C1, alpha=0.18, lw=0, label="Banda 90 % (conformal)")
    ax.plot(hoy.fecha, hoy.H_pronostico_m, color=C1, marker="o", ms=4, lw=1.8, label="Pronóstico ML (ensamble)")
    ax.plot(ib.fecha, ib.altura_media_m, color=C2, marker="s", ms=5, lw=1.2, label="INA oficial (02/10)")
    ax.vlines(ib.fecha, ib.altura_inferior_m, ib.altura_superior_m, color=C2, lw=1)
    for _, r in hoy.iterrows():
        if r.horizonte_dias in (1, 4, 7): ax.annotate(f"{r.H_pronostico_m:.2f}", (r.fecha, r.H_pronostico_m), xytext=(0, 8), textcoords="offset points", ha="center", fontsize=8)
    ax.axhline(6, color=C5, lw=1, ls="--"); ax.text(obs.index[len(obs)//2], 6.05, "alerta 6,00 m", fontsize=7, color=INK2)
    ax.set_ylabel("Altura (m)"); ax.legend(frameon=False, fontsize=7.5, loc="upper left")
    fig.suptitle("Figura 20 — Pronóstico de machine learning a 7 días para Barranqueras (emitido con datos al 02/10/2026)", x=0.01, ha="left", fontsize=10)
    pie(fig, "Ensamble LightGBM + ecuación dispersa; banda calibrada con años anteriores. Fuentes: ONS, INA/PNA, INA pronóstico oficial.")
    fig.tight_layout(rect=(0, 0.03, 1, 0.95)); fig.savefig(FIG / "F20_ML_pronostico_actual.png"); plt.close(fig)

    # métricas por régimen para LGBM2 a 3 días
    rows = []
    for h in [1, 3, 7]:
        p = pd.read_csv(R / f"B2_predicciones_h{h}.csv", parse_dates=["fecha"], index_col="fecha")
        obs_h = H.shift(-h); pr = H + p.LGBM2
        for lo, hi, nom in [(-9, 2, "aguas bajas"), (2, 4.5, "medias"), (4.5, 6, "crecida moderada"), (6, 99, "≥ alerta")]:
            m = (obs_h >= lo) & (obs_h < hi) & (pr.index.year >= 2019) & pr.notna() & obs_h.notna()
            if m.sum() > 10:
                e = (pr - obs_h)[m]; pe = (H - obs_h)[m]
                rows.append({"horizonte_dias": h, "regimen": nom, "n": int(m.sum()), "RMSE_LGBM_m": float(np.sqrt((e ** 2).mean())),
                             "RMSE_persistencia_m": float(np.sqrt((pe ** 2).mean()))})
    pd.DataFrame(rows).to_csv(R / "B2_metricas_por_regimen.csv", index=False)
    print(pd.DataFrame(rows).round(3).to_string(index=False))


if __name__ == "__main__":
    main()
