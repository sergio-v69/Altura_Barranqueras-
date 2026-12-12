"""
Análisis complementario: fuentes paraguayas (DMH / MADES-SIAGUAPY / ANNP), estaciones intermedias
del Paraná (INA/PNA), cartografía (INA geoserver + DEM), remanso, modelo M4 de corto plazo y
comparación con el pronóstico oficial del INA.

Requiere haber corrido antes modelo_barranqueras.py (usa resultados/serie_con_modelos.csv y parametros.json).
"""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LightSource, LinearSegmentedColormap
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Polygon as MplPolygon

BASE = Path(__file__).resolve().parent
DAT, GIS, OUT, FIG = BASE / "datos", BASE / "gis", BASE / "resultados", BASE / "figuras"
C1, C2, C3, C4 = "#2a78d6", "#eb6834", "#1baf7a", "#4a3aa7"
INK, INK2, GRID = "#0b0b0b", "#52514e", "#e4e3df"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": INK2, "axes.labelcolor": INK,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                     "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 130})
CAL, VAL = ("2006-01-01", "2018-12-31"), ("2019-01-01", "2026-12-31")

# Estaciones (coordenadas: INA a5 / MADES SIAGUAPY; Itaipú: emplazamiento de la presa)
EST = {
    "Itaipú (presa)": (-54.589, -25.408, "Q ONS", C1),
    "Andresito (Iguazú)": (-53.983, -25.583, "Q/H INA-PNA", C2),
    "Posadas": (-55.883, -27.367, "H PNA", INK2),
    "Yacyretá": (-56.727, -27.483, "Q INA", INK2),
    "Ituzaingó": (-56.700, -27.583, "H PNA", INK2),
    "Itá Ibaté": (-57.333, -27.423, "H PNA", INK2),
    "Asunción": (-57.640, -25.280, "H DMH/ANNP", C3),
    "Pto. Pilcomayo": (-57.650, -25.367, "Q/H PNA", C3),
    "Pto. Formosa": (-58.183, -26.183, "H PNA", C3),
    "Pilar": (-58.318, -26.881, "H DMH/MADES", C3),
    "Pto. Bermejo": (-58.506, -26.926, "H PNA", C3),
    "Corrientes": (-58.839, -27.464, "H/Q PNA", INK),
    "Barranqueras": (-58.933, -27.483, "H PNA (objetivo)", "#e34948"),
}


def pie(fig, txt):
    fig.text(0.01, 0.005, txt, fontsize=7, color=INK2, ha="left", va="bottom")


def metr(o, s):
    ok = o.notna() & s.notna(); o, s = o[ok], s[ok]; e = s - o
    return {"n": int(len(o)), "RMSE_m": float(np.sqrt((e ** 2).mean())), "NSE": float(1 - (e ** 2).sum() / ((o - o.mean()) ** 2).sum()),
            "sesgo_m": float(e.mean()), "P05_m": float(e.quantile(.05)), "P95_m": float(e.quantile(.95))}


# ------------------------------------------------------------------ cartografía
def cargar_gis():
    dem = np.load(GIS / "DEM_terrarium_005deg.npz")
    z = dem["z"].astype(float); lon0, lat0, dd = float(dem["lon0"]), float(dem["lat0"]), float(dem["d"])
    lons = lon0 + dd * np.arange(z.shape[1]); lats = lat0 - dd * np.arange(z.shape[0])
    gj = {k: json.load(open(GIS / f)) for k, f in [("limite", "INA_limite_cuenca_del_plata.geojson"),
                                                     ("tramos", "INA_tramos_rios.geojson"),
                                                     ("areas", "INA_subcuencas_areas_pluvio.geojson")]}
    return z, lons, lats, gj


def lineas(geom):
    if geom is None: return []
    if geom["type"] == "LineString": return [np.array(geom["coordinates"])]
    if geom["type"] == "MultiLineString": return [np.array(c) for c in geom["coordinates"]]
    return []


def anillos(geom):
    if geom["type"] == "Polygon": return [np.array(geom["coordinates"][0])]
    if geom["type"] == "MultiPolygon": return [np.array(p[0]) for p in geom["coordinates"]]
    return []


def grupo_subcuenca(nombre, cx, cy):
    """Asigna la subcuenca INA a una fuente por nombre y posición del centroide (aguas arriba de la confluencia)."""
    n = (nombre or "").lower()
    if cy < -27.7:                                   # aguas abajo de Corrientes: no aporta a Barranqueras
        return None
    if any(k in n for k in ["bajos submeridionales", "zona sin r", "margen derecha del paran", "salado - cuenca", "san francisco",
                            "aporte md", "iberá superior"]):
        return None                                  # drenan al Paraná aguas abajo de Barranqueras
    if any(k in n for k in ["iguaz", "foz de areia", "salto santiago"]): return "Iguazú"
    if any(k in n for k in ["acaray", "monday", "inc_yacyreta", "yacyretá corrientes", "yacyreta corrientes", "iberá"]):
        return "Incremental Itaipú–Corrientes"
    if any(k in n for k in ["ivinhema", "ivai", "iguatemi", "piquiri", "itaipu", "rosana", "guayra", "paranapanema", "tibagi", "tiete",
                            "paranaiba", "rio grande", "cuenca rio grande", "sucuriu", "rio verde", "pardo", "aguapei", "apore", "rio claro",
                            "correntes", "do peixe", "inhandui", "dourados", "sao domingos", "jupia", "porto primavera", "ilha solteira", "amambay"]):
        return "Alto Paraná (hasta Itaipú)"
    if cx < -55.0:
        return "Paraguay"
    return None


def mapas(z, lons, lats, gj):
    ext = [lons[0] - 0.025, lons[-1] + 0.025, lats[-1] - 0.025, lats[0] + 0.025]
    zt = np.where(z < 0, np.nan, z)
    cmap = LinearSegmentedColormap.from_list("hyp", ["#e9f2e1", "#cfe3b8", "#e8ddb0", "#d8b98a", "#b98b62", "#8f6a4f", "#f2efe9"])
    ls = LightSource(azdeg=315, altdeg=45)
    rgb = ls.shade(np.nan_to_num(zt, nan=0), cmap=cmap, blend_mode="soft", vert_exag=8, vmin=0, vmax=1400)
    rgb[np.isnan(zt)] = [0.84, 0.90, 0.96, 1]

    def base(ax, contornos=False):
        ax.imshow(rgb, extent=ext, origin="upper", zorder=0)
        for r in anillos(gj["limite"]["features"][0]["geometry"]):
            ax.plot(r[:, 0], r[:, 1], color=INK2, lw=0.8, ls="--", zorder=2)
        if contornos:
            cs = ax.contour(lons, lats, zt, levels=[50, 100, 200, 300, 500, 750, 1000], colors=INK2, linewidths=0.35, alpha=0.7, zorder=1)
            ax.clabel(cs, fmt="%d m", fontsize=6, inline=True)
        for f in gj["tramos"]["features"]:
            rio = f["properties"]["rio"]
            col = {"PARAGUAY": C3, "IGUAZU": C2}.get(rio, C1)
            if rio == "URUGUAY": col = "#9aa8b5"
            for l in lineas(f["geometry"]):
                ax.plot(l[:, 0], l[:, 1], color=col, lw=2.0 if rio != "URUGUAY" else 1.0, zorder=3, solid_capstyle="round")
        ax.set_xlim(-62, -44); ax.set_ylim(-32, -14); ax.set_aspect(1 / np.cos(np.radians(23)))
        ax.set_xlabel("Longitud (°)"); ax.set_ylabel("Latitud (°)")

    def esquematicos(ax):
        # Trazado ESQUEMÁTICO (no cartográfico) aguas arriba de los tramos INA, por localidades conocidas
        par = np.array([[-51.0, -20.1], [-51.6, -20.8], [-52.4, -21.8], [-52.9, -22.5], [-53.6, -23.4], [-54.25, -24.07], [-54.59, -25.41]])
        pya = np.array([[-57.68, -16.07], [-57.55, -17.6], [-57.60, -19.0], [-57.85, -20.3], [-57.88, -21.7], [-57.80, -22.6], [-57.43, -23.4], [-57.55, -24.4], [-57.64, -25.28]])
        ax.plot(par[:, 0], par[:, 1], color=C1, lw=1.6, ls=(0, (4, 2)), zorder=3)
        ax.plot(pya[:, 0], pya[:, 1], color=C3, lw=1.6, ls=(0, (4, 2)), zorder=3)

    def escala(ax, x0=-61.5, y0=-31.3, km=200):
        dlon = km / (111.32 * np.cos(np.radians(y0)))
        ax.plot([x0, x0 + dlon], [y0, y0], color=INK, lw=2.5, zorder=6); ax.text(x0 + dlon / 2, y0 + 0.25, f"{km} km", ha="center", fontsize=7, zorder=6)
        ax.annotate("N", xy=(-44.8, -14.6), xytext=(-44.8, -15.8), ha="center", fontsize=9, fontweight="bold",
                    arrowprops=dict(arrowstyle="-|>", color=INK, lw=1.2), zorder=6)

    # Mapa 1 — sistema general
    fig, ax = plt.subplots(figsize=(8.5, 8.8))
    base(ax); esquematicos(ax)
    for nom, (x, y, var, col) in EST.items():
        ax.scatter(x, y, s=34 if nom != "Barranqueras" else 70, color=col, edgecolor="white", linewidth=1.2, zorder=5)
    lab = {"Itaipú (presa)": (8, 10), "Andresito (Iguazú)": (10, -12), "Barranqueras": (-70, -18), "Corrientes": (-10, -20),
           "Asunción": (-55, 8), "Pto. Pilcomayo": (10, 0), "Pto. Formosa": (-70, 0), "Pilar": (10, 4),
           "Pto. Bermejo": (-70, -6), "Itá Ibaté": (-15, 10), "Yacyretá": (5, -16), "Posadas": (5, 10), "Ituzaingó": (-25, -24)}
    for nom, (x, y, var, col) in EST.items():
        dx, dy = lab.get(nom, (6, 6))
        ax.annotate(nom, (x, y), xytext=(dx, dy), textcoords="offset points", fontsize=7, color=INK, zorder=6,
                    bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.8),
                    arrowprops=dict(arrowstyle="-", color=INK2, lw=0.5))
    for (x0, y0, x1, y1) in [(-52.2, -21.3, -52.8, -22.3), (-57.65, -18.0, -57.62, -18.9), (-57.5, -23.6, -57.53, -24.3),
                             (-55.4, -27.0, -55.75, -27.2), (-53.6, -25.45, -54.1, -25.55), (-58.1, -26.45, -58.35, -26.8)]:
        ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="-|>", mutation_scale=12, color=INK, lw=1.1, zorder=6))
    for t, x, y, col in [("Río Paraná", -51.4, -21.6, C1), ("Río Paraguay", -57.3, -20.0, C3), ("Río Iguazú", -53.4, -25.0, C2),
                         ("Confluencia\nParaná–Paraguay", -58.3, -28.9, INK)]:
        ax.text(x, y, t, fontsize=8, color=col, fontstyle="italic", fontweight="bold", zorder=6)
    escala(ax)
    from matplotlib.lines import Line2D
    h = [Line2D([], [], color=C1, lw=2, label="Paraná (tramos INA)"), Line2D([], [], color=C2, lw=2, label="Iguazú"),
         Line2D([], [], color=C3, lw=2, label="Paraguay"),
         Line2D([], [], color=INK2, lw=1.6, ls=(0, (4, 2)), label="Trazado esquemático aguas arriba"), Line2D([], [], color=INK2, lw=0.8, ls="--", label="Límite Cuenca del Plata"),
         Line2D([], [], marker="o", ls="", color="#e34948", label="Barranqueras (objetivo)"), Line2D([], [], marker="o", ls="", color=INK2, label="Estación hidrométrica")]
    ax.legend(handles=h, loc="lower right", fontsize=7, framealpha=0.9)
    ax.set_title("Mapa 1 — Sistema hidrológico Itaipú–Iguazú–Paraguay–Barranqueras", loc="left", fontsize=11)
    pie(fig, "Fuentes: INA geoserver (límite Cuenca del Plata, tramos); estaciones INA a5 / MADES; relieve: AWS Terrain Tiles (SRTM/GMTED), remuestreo 0,05°. Proyección geográfica WGS84.")
    fig.tight_layout(rect=(0, 0.02, 1, 1)); fig.savefig(FIG / "M01_mapa_sistema.png"); plt.close(fig)

    # Mapa 2 — hipsométrico con curvas de nivel (zoom tramo bajo)
    fig, ax = plt.subplots(figsize=(9, 6.5))
    base(ax, contornos=True)
    for nom, (x, y, var, col) in EST.items():
        ax.scatter(x, y, s=30, color=col, edgecolor="white", lw=1, zorder=5); ax.text(x + 0.06, y + 0.06, nom, fontsize=7, zorder=6)
    ax.set_xlim(-60.5, -53.5); ax.set_ylim(-29.0, -24.5)
    sm = plt.cm.ScalarMappable(cmap=cmap, norm=plt.Normalize(0, 1400)); cb = fig.colorbar(sm, ax=ax, shrink=0.7, pad=0.01); cb.set_label("Elevación (m s.n.m.)")
    ax.set_title("Mapa 2 — Relieve y curvas de nivel: Alto Paraná, Iguazú y confluencia con el Paraguay", loc="left", fontsize=10)
    pie(fig, "DEM: AWS Terrain Tiles (terrarium, z6, ≈2 km) remuestreado a 0,05°. Curvas: 50–1000 m. Resolución insuficiente para planicie de inundación local.")
    fig.tight_layout(rect=(0, 0.02, 1, 1)); fig.savefig(FIG / "M02_mapa_hipsometrico.png"); plt.close(fig)

    # Mapa 3 — subcuencas aportantes
    colg = {"Alto Paraná (hasta Itaipú)": C1, "Iguazú": C2, "Paraguay": C3, "Incremental Itaipú–Corrientes": C4}
    fig, ax = plt.subplots(figsize=(8.5, 8.8))
    base(ax)
    areas = {}
    for f in gj["areas"]["features"]:
        rr = anillos(f["geometry"]); cc = np.vstack(rr).mean(axis=0)
        g = grupo_subcuenca(f["properties"]["nombre"], cc[0], cc[1])
        if g is None: continue
        areas[g] = areas.get(g, 0) + (f["properties"]["area_km2"] or 0)
        for r in anillos(f["geometry"]):
            ax.add_patch(MplPolygon(r, closed=True, fc=colg[g], ec="white", lw=0.3, alpha=0.45, zorder=1.5))
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(fc=c, alpha=0.6, label=f"{k} — {areas.get(k, 0)/1e3:,.0f} mil km² (subcuencas INA)".replace(",", ".")) for k, c in colg.items()],
              loc="lower right", fontsize=7, framealpha=0.9)
    ax.scatter(*EST["Barranqueras"][:2], s=70, color="#e34948", edgecolor="white", zorder=6)
    escala(ax)
    ax.set_title("Mapa 3 — Subcuencas aportantes agrupadas por fuente", loc="left", fontsize=11)
    pie(fig, "Polígonos: INA geoserver, capa siyah:areas_pluvio (agregación de precipitación). Agrupación por nombre; superficies son las de las subcuencas cargadas, no el área total de cada cuenca.")
    fig.tight_layout(rect=(0, 0.02, 1, 1)); fig.savefig(FIG / "M03_mapa_subcuencas.png"); plt.close(fig)
    pd.Series(areas, name="area_km2").to_csv(OUT / "areas_subcuencas_por_fuente.csv")
    return areas


# ------------------------------------------------------------------ perfil longitudinal
def perfil(z, lons, lats, gj, d):
    def cadena(nombres, inicio):
        segs, vistos = [], set()
        for f in gj["tramos"]["features"]:
            nm = f["properties"]["nombre"]
            if nm in nombres and f["geometry"] and nm not in vistos:   # hay tramos duplicados en la capa
                vistos.add(nm)
                for l in lineas(f["geometry"]): segs.append(l)
        pts = [np.array(inicio)]; rest = segs[:]
        while rest:
            last = pts[-1]
            dist = [min(np.hypot(*(s[0] - last)), np.hypot(*(s[-1] - last))) for s in rest]
            i = int(np.argmin(dist)); s = rest.pop(i)
            if np.hypot(*(s[-1] - last)) < np.hypot(*(s[0] - last)): s = s[::-1]
            pts.extend(list(s))
        p = np.array(pts)
        km = np.r_[0, np.cumsum(np.hypot(np.diff(p[:, 0]) * 111.32 * np.cos(np.radians(p[1:, 1])), np.diff(p[:, 1]) * 110.57))]
        return p, km

    def zmin(x, y, r=1):
        i = int(round((lats[0] - y) / 0.05)); j = int(round((x - lons[0]) / 0.05))
        w = z[max(i - r, 0):i + r + 1, max(j - r, 0):j + r + 1]; return float(np.nanmin(w))

    pP, kP = cadena(["Puerto Iguazu - Yacyreta", "Yacyreta - Corrientes"], (-54.59, -25.59))
    pY, kY = cadena(["Puerto Pilcomayo - Puerto Formosa", "Puerto Formosa - Desembocadura"], (-57.65, -25.37))
    def km_de(p, km, x, y): return float(km[np.argmin(np.hypot(p[:, 0] - x, p[:, 1] - y))])
    zP = np.array([zmin(x, y) for x, y in pP])
    filas = []
    ult = d.iloc[-1]
    obs = {"Itá Ibaté": 52.42 + float(d.H_ItaIbate.dropna().iloc[-1]), "Corrientes": 42.39 + float(d.H_Corrientes.dropna().iloc[-1])}
    for nom in ["Posadas", "Yacyretá", "Ituzaingó", "Itá Ibaté", "Corrientes", "Barranqueras"]:
        x, y = EST[nom][:2]
        filas.append({"estacion": nom, "rio": "Paraná", "km_desde_conf_Iguazu": km_de(pP, kP, x, y), "cota_DEM_m": zmin(x, y),
                      "cota_escala_m_IGN": obs.get(nom, np.nan)})
    for nom in ["Pto. Pilcomayo", "Pto. Formosa", "Pilar", "Pto. Bermejo"]:
        x, y = EST[nom][:2]
        filas.append({"estacion": nom, "rio": "Paraguay", "km_desde_Pilcomayo": km_de(pY, kY, x, y), "cota_DEM_m": zmin(x, y)})
    tab = pd.DataFrame(filas); tab.to_csv(OUT / "perfil_longitudinal_estaciones.csv", index=False)

    fig, ax = plt.subplots(2, 1, figsize=(10, 6.8), gridspec_kw={"height_ratios": [1.4, 1]})
    zs = pd.Series(zP).rolling(9, center=True, min_periods=1).min()
    kfin = tab[tab.estacion == "Barranqueras"].km_desde_conf_Iguazu.iloc[0] + 40
    msk = kP <= kfin; kP, zs, zP = kP[msk], zs[msk].reset_index(drop=True), zP[msk]
    ax[0].plot(kP, zs, color=C1, lw=1.2, label="Cota mínima DEM a lo largo del cauce (≈ nivel de agua/planicie)")
    ax[0].text(15, zs.iloc[0] - 22, "aguas abajo de Itaipú (embalse ≈ 220 m, ONS)\ny desembocadura del Iguazú", fontsize=7, color=INK2)
    tp = tab[tab.rio == "Paraná"]
    for _, r in tp.iterrows():
        ax[0].scatter(r.km_desde_conf_Iguazu, r.cota_DEM_m, color=INK, s=18, zorder=4)
        ax[0].annotate(r.estacion, (r.km_desde_conf_Iguazu, r.cota_DEM_m), xytext=(0, 10 if r.estacion != "Corrientes" else -16), textcoords="offset points", fontsize=7, ha="center")
        if not np.isnan(r.cota_escala_m_IGN):
            ax[0].scatter(r.km_desde_conf_Iguazu, r.cota_escala_m_IGN, marker="s", color=C2, s=22, zorder=5)
    ax[0].scatter([], [], marker="s", color=C2, label="Cota de agua por escala (cero IGN INA + lectura 01/10/2026)")
    kY0 = km_de(pP, kP, -58.55, -27.30)
    ax[0].axvline(kY0, color=C3, lw=1, ls=":"); ax[0].text(kY0 - 5, 140, "confluencia\nRío Paraguay", fontsize=7, color=C3, ha="right")
    sl = (zs.iloc[np.searchsorted(kP, tp.km_desde_conf_Iguazu.min())] - zs.iloc[-1]) / (kP[-1] - tp.km_desde_conf_Iguazu.min())
    ax[0].set_ylabel("Cota (m s.n.m.)"); ax[0].legend(frameon=False, fontsize=7, loc="upper right")
    ax[0].set_title(f"Paraná: Puerto Iguazú → Corrientes/Barranqueras (pendiente media DEM ≈ {sl*100:.1f} cm/km)", loc="left", fontsize=9)
    zY = pd.Series([zmin(x, y) for x, y in pY]).rolling(9, center=True, min_periods=1).min()
    ax[1].plot(kY, zY, color=C3, lw=1.2)
    for _, r in tab[tab.rio == "Paraguay"].iterrows():
        ax[1].scatter(r.km_desde_Pilcomayo, r.cota_DEM_m, color=INK, s=18, zorder=4)
        ax[1].annotate(r.estacion, (r.km_desde_Pilcomayo, r.cota_DEM_m), xytext=(0, 8), textcoords="offset points", fontsize=7, ha="center")
    ax[1].set_xlabel("Distancia a lo largo del cauce (km)"); ax[1].set_ylabel("Cota (m s.n.m.)")
    ax[1].set_title("Paraguay: Puerto Pilcomayo → desembocadura en el Paraná", loc="left", fontsize=9)
    fig.suptitle("Figura 11 — Perfil longitudinal aproximado del sistema fluvial", x=0.01, ha="left", fontsize=11)
    pie(fig, "Trazas: tramos INA geoserver. Cotas: DEM AWS Terrain Tiles 0,05° (mín. en 3×3 celdas; ± varios m).\nEmbalse Itaipú ≈ 220 m (ONS). Ceros IGN: INA a5 (Corrientes 42,39; Itá Ibaté 52,42). Barranqueras sin cero publicado en a5.")
    fig.tight_layout(rect=(0, 0.05, 1, 0.97)); fig.savefig(FIG / "F11_perfil_longitudinal.png"); plt.close(fig)
    return tab


# ------------------------------------------------------------------ diagramas
def caja(ax, x, y, w, h, txt, fc, ec=INK2, fs=8, bold=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.02", fc=fc, ec=ec, lw=1))
    ax.text(x + w / 2, y + h / 2, txt, ha="center", va="center", fontsize=fs, fontweight="bold" if bold else "normal", wrap=True)


def flecha(ax, a, b, txt=None, col=INK):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=12, color=col, lw=1.2))
    if txt: ax.text((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + 0.02, txt, fontsize=7, ha="center", color=INK2)


def diagramas(par):
    p = par["M1_parametros"]; lg = par["M1_retardos_dias"]
    K = p["K_Muskingum_d"]; c0 = 0.5 / (K + 0.5); c2 = (K - 0.5) / (K + 0.5)
    # F12 conceptual
    fig, ax = plt.subplots(figsize=(10.5, 5.2)); ax.set_xlim(0, 1.04); ax.set_ylim(0, 1); ax.axis("off")
    caja(ax, 0.02, 0.72, 0.2, 0.16, "Itaipú\nQ defluente (ONS)\nturbinado + vertido", "#dbe8f8", bold=True)
    caja(ax, 0.02, 0.45, 0.2, 0.16, "Río Iguazú\nQ Andresito (INA/PNA)\n(Salto Caxias si falta)", "#fde2d6", bold=True)
    caja(ax, 0.02, 0.10, 0.2, 0.16, "Río Paraguay\nQ Pto. Pilcomayo (PNA)\nH Formosa / Pilar", "#d3f1e5", bold=True)
    caja(ax, 0.30, 0.72, 0.15, 0.16, f"Retardo puro\n{lg['Itaipu']} d", "white")
    caja(ax, 0.30, 0.45, 0.15, 0.16, f"Retardo puro\n{lg['Iguazu']} d\n× λ = {p['lambda_Iguazu']:.2f}", "white")
    caja(ax, 0.50, 0.55, 0.21, 0.22, f"Almacenamiento y\natenuación\n(Yacyretá + planicie)\nMuskingum K = {K:.1f} d, X ≈ 0", "#ece9f8")
    caja(ax, 0.52, 0.10, 0.18, 0.16, f"Aporte lateral\n× μ = {p['mu_Paraguay']:.2f}\nretardo {lg['Paraguay']} d", "white")
    caja(ax, 0.75, 0.36, 0.1, 0.2, "Σ  Qt\n(caudal total\nequivalente)", "#f4f3ef", bold=True)
    caja(ax, 0.875, 0.36, 0.12, 0.2, "H\nBarranqueras\n= a + b·ln(Qt)", "#fbd9d9", bold=True)
    flecha(ax, (0.22, 0.80), (0.30, 0.80)); flecha(ax, (0.22, 0.53), (0.30, 0.53))
    flecha(ax, (0.45, 0.80), (0.52, 0.70)); flecha(ax, (0.45, 0.53), (0.52, 0.62))
    flecha(ax, (0.70, 0.66), (0.76, 0.50)); flecha(ax, (0.22, 0.18), (0.52, 0.18)); flecha(ax, (0.70, 0.18), (0.76, 0.42))
    flecha(ax, (0.85, 0.46), (0.875, 0.46))
    ax.add_patch(FancyArrowPatch((0.94, 0.36), (0.62, 0.10), connectionstyle="arc3,rad=-0.35", arrowstyle="-|>", mutation_scale=10, color=C3, lw=1, ls="--"))
    ax.text(0.86, 0.12, "remanso: el nivel del Paraná\nfrena al Paraguay (Pto. Bermejo)", fontsize=7, color=C3)
    ax.text(0.02, 0.96, "Figura 12 — Modelo conceptual: entradas, retardos, almacenamiento, propagación y salida", fontsize=11)
    ax.text(0.30, 0.93, "≈ 3–4 días de viaje Itaipú → Barranqueras (pico de correlación) + ≈ 4 días de residencia", fontsize=8, color=INK2)
    fig.savefig(FIG / "F12_modelo_conceptual.png", bbox_inches="tight"); plt.close(fig)

    # F13 diagrama matemático
    fig, ax = plt.subplots(figsize=(10, 4.6)); ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    eqs = [
        (r"$I(t) = Q_{Itaip\'u}(t-%d) + %.3f\,Q_{Iguaz\'u}(t-%d)$" % (lg["Itaipu"], p["lambda_Iguazu"], lg["Iguazu"]), "entrada al tramo (m³/s)"),
        (r"$O(t) = %.3f\,I(t) + %.3f\,I(t-1) + %.3f\,O(t-1)$" % (c0, c0, c2), "tránsito Muskingum, K = %.2f d, X ≈ 0" % K),
        (r"$Q_t(t) = O(t) + %.3f\,Q_{Paraguay}(t-%d) %+.0f$" % (p["mu_Paraguay"], lg["Paraguay"], p["q0_m3s"]), "caudal total equivalente (m³/s)"),
        (r"$H_{Barranqueras}(t) = %.3f + %.3f\,\ln\!\left(Q_t/10\,000\right)$" % (p["a_m"], p["b_m"]), "curva H–Q calibrada (m, escala PNA)"),
        (r"$H(t+h) = H_{obs}(t) + g_h\,[H_{M1}(t+h)-H_{M1}(t)] + r_h$", "pronóstico operativo M3 (actualización de estado)"),
    ]
    for i, (e, c) in enumerate(eqs):
        y = 0.82 - i * 0.17
        ax.text(0.03, y, e, fontsize=13, va="center"); ax.text(0.70, y, c, fontsize=8, color=INK2, va="center")
    ax.text(0.03, 0.97, "Figura 13 — Modelo matemático calibrado (2006–2018) con sus coeficientes", fontsize=11, va="top")
    ax.text(0.03, 0.02, "Validación: 2019–2026 NSE 0,75 · crecida 2015–16 (fuera de calibración) NSE 0,96 · M3 a 1 día RMSE 13 cm", fontsize=8, color=INK2)
    fig.savefig(FIG / "F13_modelo_matematico.png", bbox_inches="tight"); plt.close(fig)


# ------------------------------------------------------------------ remanso, consistencia, M4, ANNP, INA oficial
def analisis(d, s):
    res = {}
    # remanso: H Pto. Bermejo (Paraguay a ~40 km de la boca) explicada por Q Paraguay y por H Barranqueras
    x = d[["H_Bermejo", "Q_Pilcomayo", "H_Barranqueras"]].dropna()["2006":]
    X1 = np.c_[np.ones(len(x)), np.log(x.Q_Pilcomayo)]; b1 = np.linalg.lstsq(X1, x.H_Bermejo, rcond=None)[0]
    X2 = np.c_[X1, x.H_Barranqueras]; b2 = np.linalg.lstsq(X2, x.H_Bermejo, rcond=None)[0]
    r2a = 1 - np.var(x.H_Bermejo - X1 @ b1) / np.var(x.H_Bermejo); r2b = 1 - np.var(x.H_Bermejo - X2 @ b2) / np.var(x.H_Bermejo)
    res["remanso"] = {"R2_solo_Q_Paraguay": r2a, "R2_con_H_Barranqueras": r2b, "dH_Bermejo_por_m_de_Barranqueras": b2[2]}
    # efecto inverso: el residuo de M1 en Barranqueras ¿depende del nivel del Paraguay?
    rr = (s.H - s.H_M1).rename("res").to_frame().join(d.H_Formosa).dropna()
    res["residuo_M1_vs_H_Formosa_corr"] = float(rr.res.corr(rr.H_Formosa))
    # consistencia entre fuentes
    for a, b, nom in [("H_PY_Pilar", "H_Bermejo", "Pilar (DMH/MADES) vs Pto. Bermejo (PNA/INA)"),
                      ("H_PY_PasoDePatria", "H_ItaIbate", "Paso de Patria (DMH) vs Itá Ibaté (PNA)")]:
        q = d[[a, b]].dropna(); df = q[a] - q[b]
        res[nom] = {"n": len(q), "corr": float(q[a].corr(q[b])), "dif_media_m": float(df.mean()), "dif_desvio_m": float(df.std()),
                    "dias_|dif-mediana|>1m": int(((df - df.median()).abs() > 1).sum())}
    # M4: corto plazo con estaciones intermedias (Itá Ibaté, 2 d aguas arriba) + Formosa
    fh = []
    for h in [1, 2, 3]:
        y = d.H_Barranqueras.shift(-h) - d.H_Barranqueras
        X = pd.DataFrame({"dIta0": d.H_ItaIbate.diff(), "dIta1": d.H_ItaIbate.diff().shift(1), "dIta2": d.H_ItaIbate.diff().shift(2),
                          "dB0": d.H_Barranqueras.diff(), "dFor0": d.H_Formosa.diff(),
                          "dM1": (s.H_M1.shift(-h) - s.H_M1).reindex(d.index), "c": 1.0})
        cal = X.notna().all(axis=1) & y.notna() & (d.index >= CAL[0]) & (d.index <= CAL[1])
        bta = np.linalg.lstsq(X[cal].values, y[cal].values, rcond=None)[0]
        pr = d.H_Barranqueras + X @ bta
        v = slice(*VAL)
        m4 = metr(d.H_Barranqueras.shift(-h)[v], pr[v]); per = metr(d.H_Barranqueras.shift(-h)[v], d.H_Barranqueras[v])
        fh.append({"horizonte_dias": h, "RMSE_M4_m": m4["RMSE_m"], "RMSE_persistencia_m": per["RMSE_m"], "NSE_M4": m4["NSE"],
                   **{f"coef_{k}": float(c) for k, c in zip(X.columns, bta)}})
        if h == 2: res["M4_coef_h2"] = dict(zip(X.columns, map(float, bta)))
        d[f"M4_h{h}"] = pr
    fh = pd.DataFrame(fh); fh.to_csv(OUT / "M4_corto_plazo_estaciones_intermedias.csv", index=False)
    # pronóstico M4 desde el último dato con Itá Ibaté
    t0 = d[["H_Barranqueras", "H_ItaIbate", "H_Formosa"]].dropna().index[-1]
    res["M4_pronostico"] = {f"{(t0 + pd.Timedelta(days=h)).date()}": float(d.loc[t0, f"M4_h{h}"]) for h in [1, 2, 3] if pd.notna(d.loc[t0, f"M4_h{h}"])}
    res["M4_t0"] = str(t0.date())
    return res, fh


def figuras_extra(d, s, res, fh):
    # F14 remanso
    x = d[["H_Bermejo", "H_Barranqueras", "Q_Pilcomayo"]].dropna()["2006":]
    fig, ax = plt.subplots(1, 2, figsize=(10, 4.2))
    sc = ax[0].scatter(x.Q_Pilcomayo / 1e3, x.H_Bermejo, c=x.H_Barranqueras, s=4, cmap="Blues", vmin=0, vmax=7.5)
    cb = fig.colorbar(sc, ax=ax[0]); cb.set_label("H Barranqueras (m)")
    ax[0].set_xlabel("Q Paraguay en Pto. Pilcomayo (miles de m³/s)"); ax[0].set_ylabel("H Pto. Bermejo (m)")
    ax[0].set_title("Mismo caudal del Paraguay, más nivel\ncuando el Paraná está alto", fontsize=9, loc="left")
    r = res["remanso"]
    ax[1].bar(["Solo Q Paraguay", "Q Paraguay +\nH Barranqueras"], [r["R2_solo_Q_Paraguay"], r["R2_con_H_Barranqueras"]], color=[C3, C1], width=0.5)
    for i, v in enumerate([r["R2_solo_Q_Paraguay"], r["R2_con_H_Barranqueras"]]): ax[1].text(i, v + 0.01, f"{v:.2f}", ha="center")
    ax[1].set_ylim(0, 1); ax[1].set_ylabel("R² del nivel en Pto. Bermejo"); ax[1].set_title(f"Cada metro en Barranqueras sube\n{r['dH_Bermejo_por_m_de_Barranqueras']:.2f} m el Paraguay en Bermejo", fontsize=9, loc="left")
    fig.suptitle("Figura 14 — Efecto de remanso del Paraná sobre el tramo final del Paraguay (2006–2026)", x=0.01, ha="left", fontsize=11)
    pie(fig, "Fuente: INA a5 / PNA (Pto. Bermejo, Pto. Pilcomayo, Barranqueras). Regresión lineal sobre ln Q.")
    fig.tight_layout(rect=(0, 0.03, 1, 0.95)); fig.savefig(FIG / "F14_remanso.png"); plt.close(fig)

    # F15 ANNP máximos anuales Asunción vs Barranqueras
    a = pd.read_csv(DAT / "ANNP_Asuncion_max_min_anual_1980_2026.csv", comment="#")
    hb = pd.read_csv(DAT / "INA_PNA_alturas_caudales_diarios_1970_2026.csv", parse_dates=["fecha"], index_col="fecha").H_Barranqueras
    mb = hb.groupby(hb.index.year).max()
    a["H_max_Barranqueras_m"] = a.anio.map(mb)
    a.to_csv(OUT / "maximos_anuales_Asuncion_Barranqueras.csv", index=False)
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.plot(a.anio, a.H_max_cm / 100, color=C3, marker="o", ms=3, label="Máx. anual Paraguay en Asunción (ANNP)")
    ax.plot(a.anio, a.H_max_Barranqueras_m, color=C1, marker="o", ms=3, label="Máx. anual Paraná en Barranqueras (PNA)")
    for yy in [1983, 1992, 1998, 2014, 2016, 2019]:
        ax.annotate(str(yy), (yy, a.loc[a.anio == yy, "H_max_cm"].iloc[0] / 100), xytext=(0, 6), textcoords="offset points", fontsize=7, ha="center", color=INK2)
    rr = a[["H_max_cm", "H_max_Barranqueras_m"]].dropna().corr().iloc[0, 1]
    ax.set_ylabel("Altura (m, escalas locales)"); ax.legend(frameon=False, fontsize=8, loc="upper right")
    ax.set_title(f"Correlación de máximos anuales: r = {rr:.2f}", fontsize=9, loc="left")
    fig.suptitle("Figura 15 — Crecidas del Paraguay (Asunción) y del Paraná (Barranqueras), 1980–2026", x=0.01, ha="left", fontsize=11)
    pie(fig, "Fuentes: ANNP, gráfico «Niveles máximos y mínimos anuales – Estación Asunción» (transcripto; 2026 parcial); INA a5 / PNA.")
    fig.tight_layout(rect=(0, 0.03, 1, 0.95)); fig.savefig(FIG / "F15_maximos_anuales_ANNP.png"); plt.close(fig)
    res["corr_maximos_anuales"] = float(rr)

    # F16 comparación con el pronóstico oficial INA
    ina = pd.read_csv(DAT / "INA_pronostico_oficial_2026-10-02.csv", comment="#", parse_dates=["fecha"])
    ib = ina[ina.estacion == "Barranqueras"]
    pa = pd.read_csv(OUT / "pronostico_actual.csv", parse_dates=["fecha"])
    obs = d.H_Barranqueras.dropna()["2026-08-20":]
    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    ax.plot(obs.index, obs, color=INK, lw=1.3, label="Observada (PNA)")
    ax.scatter([pd.Timestamp("2026-10-02")], [4.07], color=INK, s=12)
    ax.fill_between(ib.fecha, ib.altura_inferior_m, ib.altura_superior_m, color=C2, alpha=0.15, lw=0, label="INA oficial: rango")
    ax.plot(ib.fecha, ib.altura_media_m, color=C2, marker="s", ms=4, label="INA oficial: valor central (02/10)")
    cols = [c for c in pa.columns if c.endswith("(m)")]
    for c, col in zip(cols, [C1, C3, C4]):
        ax.plot(pa.fecha, pa[c], color=col, marker="o", ms=3, lw=1.1, label="Este modelo: " + c.replace(" (m)", "").lower())
    if res.get("M4_pronostico"):
        f4 = pd.to_datetime(list(res["M4_pronostico"].keys())); ax.plot(f4, list(res["M4_pronostico"].values()), color="#e34948", marker="D", ms=4, lw=1, label="M4 (Itá Ibaté + Formosa)")
    ax.axhline(6, color="#e34948", lw=1, ls="--"); ax.text(obs.index[len(obs) // 2], 6.05, "alerta 6,00 m", fontsize=7, color=INK2)
    ax.set_ylabel("Altura (m)"); ax.legend(frameon=False, fontsize=7, loc="upper left")
    fig.suptitle("Figura 16 — Pronóstico para Barranqueras: este modelo vs. pronóstico oficial INA (emitido 02/10/2026)", x=0.01, ha="left", fontsize=10)
    pie(fig, "Fuente: INA geoserver (siyah:tabprono_parana, last_prono_public_by_var); este modelo con caudales futuros por escenario.")
    fig.tight_layout(rect=(0, 0.03, 1, 0.95)); fig.savefig(FIG / "F16_comparacion_INA.png"); plt.close(fig)


def main():
    d = pd.read_csv(DAT / "serie_integrada_diaria_2000_2026.csv", parse_dates=["fecha"], index_col="fecha").asfreq("D")
    s = pd.read_csv(OUT / "serie_con_modelos.csv", parse_dates=["fecha"], index_col="fecha")
    par = json.load(open(OUT / "parametros.json"))
    z, lons, lats, gj = cargar_gis()
    areas = mapas(z, lons, lats, gj)
    tab = perfil(z, lons, lats, gj, d)
    diagramas(par)
    res, fh = analisis(d, s)
    figuras_extra(d, s, res, fh)
    res["areas_km2"] = areas
    json.dump(res, open(OUT / "analisis_complementario.json", "w"), indent=2, ensure_ascii=False, default=float)
    print(json.dumps(res, indent=1, ensure_ascii=False, default=float)); print(fh.round(3)); print(tab.round(1))


if __name__ == "__main__":
    main()
