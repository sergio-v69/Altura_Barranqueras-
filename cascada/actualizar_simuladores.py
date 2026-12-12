"""Lleva los parámetros vigentes de M5 (general y El Niño), las bandas operativas, los tiempos de viaje y la serie
semanal de validación a los simuladores (servidor/index.html y simulador/simulador_barranqueras.html).
Correr después de modelo_cascada.py, validar_wf.py, parametros_finales.py y el_nino/parametros_el_nino.py."""
import json, re
from pathlib import Path
import numpy as np, pandas as pd
from scipy.signal import lfilter
AB = Path(__file__).resolve().parents[1]
PG = json.load(open(AB / "cascada/resultados/parametros_M5_simulador.json"))
PN = json.load(open(AB / "el_nino/resultados/parametros_M5_El_Nino.json"))
WF = json.load(open(AB / "cascada/resultados/validacion_walkforward.json"))["walkforward_simulacion"]
S = pd.read_csv(AB / "cascada/resultados/simulacion_walkforward.csv", parse_dates=["fecha"], index_col="fecha")
S.M5c.resample("W").mean().to_frame("M5c").to_csv(AB / "cascada/resultados/M5_semanal.csv", index_label="fecha")
W = S.M5c.resample("W").mean()

def viaje(Kup, P):
    """tiempos (días) en que llega el 50 % y el 95 % de un cambio sostenido aguas arriba"""
    n = 80; x = np.zeros(n); x[5] = 1
    m = lambda v, K: lfilter([0.5 / (K + .5)] * 2, [1, -(K - .5) / (K + .5)], v)
    y = m(x, Kup); L = P["lags"]["Yacyreta"]; y = np.r_[np.zeros(L), y[:-L]]; y = m(y, P["n1"]["K"]); y /= y.sum()
    c = np.cumsum(y); t = np.arange(n) - 5
    return [round(float(np.interp(.5, c, t)), 1), round(float(np.interp(.95, c, t)), 1)]

r6 = lambda d: {k: round(v, 6) for k, v in d.items()}
js = lambda P: json.dumps({"lags": P["lags"], "n1": r6(P["n1"]), "n2": r6(P["n2"]), "BP05": P["BP05"], "BP95": P["BP95"], "qtmax": PG["qtmax"]})
V = {k: {"it": viaje(P["n2"]["K1"], P), "ig": viaje(P["n2"]["K2"], P)} for k, P in (("todos", PG), ("nino", PN))}
LINEA = (f"const M5 = {js(PG)}; let YOFF = 0; const M5N = {js(PN)}; let M5A = M5N; "
         f"const VIAJE = {{todos:{{it:{V['todos']['it']},ig:{V['todos']['ig']}}}, nino:{{it:{V['nino']['it']},ig:{V['nino']['ig']}}}}};")
f2 = lambda v, d=2: f"{v:.{d}f}".replace(".", ",")
g, n = PG, PN
EQ = (f'<div class="eq">Nivel 2  Yacyretá:    Q_Y(t) = Musk[Q_Itaipú(t)], K = {f2(g["n2"]["K1"])} d  +  {f2(g["n2"]["lam"],3)}·Musk[Q_Iguazú(t)], K = {f2(g["n2"]["K2"])} d  +  {g["n2"]["q"]:.0f}\n'
      f'Nivel 1  Barranqueras: Q_t(t) = Musk[Q_Y(t−{g["lags"]["Yacyreta"]})], K = {f2(g["n1"]["K"])} d  +  Q_Paraguay(t)\n'
      f'                       H(t)  = {f2(g["n1"]["a"],3)} + {f2(g["n1"]["b"],3)}·ln(Q_t/10.000) + corrección del día</div>')
m5c, m5n1, m1b = WF["M5c"], WF["M5n1"], WF["M1b"]
P1 = (f'<p style="margin-top:10px">El control directo de Barranqueras es <b>el caudal que sale de Yacyretá más el del Paraguay</b>: el modelo usa Yacyretá medido hasta hoy y, hacia adelante, el cambio que producen Itaipú y el Iguazú (las barras). Itaipú, Porto Primavera y Jupiá son señales anticipatorias aguas arriba y no se suman dos veces con Yacyretá. '
      f'Desde la auditoría del 06/10/2026 el Paraguay se suma completo al caudal total, sin término de remanso aparte: con los dos términos los parámetros no se podían separar y cambiaban de un año a otro; la forma simple rinde igual o mejor y su curva (a = {f2(g["n1"]["a"])}, b = {f2(g["n1"]["b"])}) coincide con la curva altura–caudal de Corrientes 2011–2026 (1,17 y 4,52).</p>'
      f'<p>Validación con recalibración anual 2019–2026: RMSE <b>{f2(m5c["RMSE_m"])} m</b> solo con caudales (M1b {f2(m1b["RMSE_m"])} m; M1 original 0,62 m) y <b>{f2(m5n1["RMSE_m"])} m</b> con Yacyretá medido. '
      f'Pronóstico con Yacyretá medido: 8 cm a 1 día, 14 cm a 3 días y 20 cm a 4 días; desde el día 7 ya no supera a la persistencia, así que más allá de 5–6 días la curva es un escenario, no un pronóstico. Las bandas P5–P95 salen del error real de esos pronósticos. '
      f'Porto Primavera y Jupiá no mejoraron el pronóstico porque Itaipú regula su descarga; se muestran como señal de alerta temprana. El caudal medido en Puerto Bermejo (serie 35887) no se usa: tiene años en cero (2007–2015) y termina en agosto de 2025.</p>'
      f'<p><b>Calibración El Niño</b> (activada por defecto: ONI de NOAA +2,16 en jul–sep 2026, El Niño fuerte en curso): misma ecuación calibrada solo con los episodios El Niño 2006–2026. K Yacyretá→Barranqueras {f2(n["n1"]["K"])} d, K Itaipú→Yacyretá {f2(n["n2"]["K1"])} d, Iguazú {f2(n["n2"]["lam"],3)}·Musk(K {f2(n["n2"]["K2"])} d) + {n["n2"]["q"]:.0f}; '
      f'H = {f2(n["n1"]["a"],3)} + {f2(n["n1"]["b"],3)}·ln(Q_t/10.000). Evaluada dejando cada episodio afuera: error {f2(n["RMSE_sim_dejando_episodio"])} m en días de El Niño. '
      f'Con El Niño la onda viaja más lento: mitad del efecto de Itaipú a ~{f2(V["nino"]["it"][0],1)} días y 95 % a ~{f2(V["nino"]["it"][1],0)} días (calibración general: {f2(V["todos"]["it"][0],1)} y {f2(V["todos"]["it"][1],0)} días).</p>')
HINT_VJ = (f'El viaje hasta Barranqueras lo calcula el modelo: las marcas del gráfico muestran cuándo llega la mitad del efecto '
           f'(~{f2(V["todos"]["it"][0],1)} días; ~{f2(V["nino"]["it"][0],1)} con la calibración El Niño) y el 95 % (~{f2(V["todos"]["it"][1],0)} días; ~{f2(V["nino"]["it"][1],0)} con El Niño). El Paraguay suma su caudal en el mismo día.</p>')

for path in (AB / "servidor/index.html", AB / "simulador/simulador_barranqueras.html"):
    s = path.read_text(encoding="utf-8")
    def rep(pat, new, flags=re.S):
        global s
        s2, k = re.subn(pat, lambda _m: new, s, count=1, flags=flags)
        assert k == 1, (path.name, pat[:60]); s = s2
    rep(r"^const M5 = .*?$", LINEA, re.M)
    rep(r'<div class="eq">Nivel 2.*?</div>\s*<p style="margin-top:10px">El control directo.*?</p><p>Validación.*?</p><p><b>Calibración El Niño</b>.*?</p>', EQ + "\n    " + P1)
    rep(r"El viaje hasta Barranqueras lo calcula el modelo:.*?</p>", HINT_VJ)
    s = s.replace("con remanso del Paraguay), calibrado", "más el caudal del Paraguay), calibrado")
    s = s.replace("tránsito en cascada Itaipú + Iguazú → Yacyretá → Barranqueras, con el Paraguay inferior en remanso.", "tránsito en cascada Itaipú + Iguazú → Yacyretá → Barranqueras, más el caudal del Paraguay.")
    s = s.replace("(este último incluye el efecto de remanso en la confluencia)", "(se suma completo al caudal total)")
    rep(r'const MET = \{.*?"M5": \{[^}]*\}', None if False else re.search(r'const MET = \{.*?"M5": \{[^}]*\}', s, re.S).group(0).rsplit('"M5":', 1)[0]
        + f'"M5": {{"RMSE": {m5c["RMSE_m"]:.2f}, "NSE": {m5c["NSE"]:.2f}, "sesgo": {m5c["sesgo_m"]:.2f}}}')
    vx = re.search(r"^const VX = (.*?);$", s, re.M); VX = json.loads(vx.group(1))
    VX["M5"] = [None if pd.isna(W.get(pd.Timestamp(f))) else round(float(W.get(pd.Timestamp(f))), 2) for f in VX["f"]]
    s = s.replace(vx.group(0), "const VX = " + json.dumps(VX) + ";")
    path.write_text(s, encoding="utf-8"); print("ok", path.name)
print(LINEA[:160]); print(V)
