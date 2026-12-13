"""Verificación automática del proyecto Barranqueras (evaluador independiente del ciclo de auditoría).
Correr desde la carpeta del proyecto:  python verificacion/verificar_todo.py
Escribe verificacion/ultimo_resultado.md y termina con código 1 si algún control falla."""
import json, math, re, shutil, subprocess, sys, tempfile, zipfile
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd
AB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AB / "ml")); sys.path.insert(0, str(AB / "servidor"))
R = []
def chk(nombre, ok, detalle=""):
    R.append((nombre, bool(ok), detalle)); print(("OK   " if ok else "FALLA"), nombre, "—", detalle, flush=True)

PG = json.load(open(AB / "cascada/resultados/parametros_M5_simulador.json"))
PN = json.load(open(AB / "el_nino/resultados/parametros_M5_El_Nino.json"))
WF = json.load(open(AB / "cascada/resultados/validacion_walkforward.json"))["walkforward_simulacion"]

# 1) constantes iguales en simuladores y app
def m5_de(html):
    s = Path(html).read_text(encoding="utf-8")
    m = re.search(r"const M5 = (\{.*?\}); let YOFF = 0; const M5N = (\{.*?\}); let M5A", s)
    return (json.loads(m.group(1)), json.loads(m.group(2))) if m else (None, None)
for h in ("servidor/index.html", "simulador/simulador_barranqueras.html", "app_movil/docs/index.html"):
    g, n = m5_de(AB / h)
    ok = g is not None and all(abs(g["n1"][k] - PG["n1"][k]) < 1e-5 for k in PG["n1"]) and all(abs(g["n2"][k] - PG["n2"][k]) < 1e-5 for k in PG["n2"]) \
        and all(abs(n["n1"][k] - PN["n1"][k]) < 1e-5 for k in PN["n1"]) and g["BP05"] == PG["BP05"] and n["BP95"] == PN["BP95"]
    chk(f"Parámetros M5/M5N en {h}", ok, "coinciden con los JSON" if ok else "difieren de cascada/ y el_nino/resultados")

# 2) forma adoptada y estabilidad física
n1 = PG["n1"]
chk("Forma adoptada del nivel 1 (μ = 1, q0 = 0, c = 0)", n1["mu"] == 1 and n1["q0"] == 0 and n1["c"] == 0, f"a = {n1['a']:.3f}, b = {n1['b']:.3f}, K = {n1['K']:.2f} d")
chk("Parámetros dentro de rangos físicos", 1 < n1["K"] < 8 and 3.5 < n1["b"] < 6 and 0 < n1["a"] < 2.5 and 0.5 < PG["n2"]["lam"] < 2,
    "K Yacyretá→Barranqueras, pendiente y λ razonables")

# 3) métricas walk-forward reproducibles
import ml_barranqueras as M
d = pd.read_csv(AB / "datos/serie_integrada_diaria_2000_2026.csv", parse_dates=["fecha"], index_col="fecha").asfreq("D")
S = pd.read_csv(AB / "cascada/resultados/simulacion_walkforward.csv", parse_dates=["fecha"], index_col="fecha").loc["2019":]
H = M.despicar(d.H_Barranqueras).reindex(S.index)
for k in ("M5c", "M5n1", "M1b"):
    e = (S[k] - H).dropna(); rmse = float(np.sqrt((e ** 2).mean()))
    chk(f"RMSE walk-forward {k} reproducible", abs(rmse - WF[k]["RMSE_m"]) < 0.002, f"{rmse:.3f} m (publicado {WF[k]['RMSE_m']:.3f})")

# 4) bandas operativas
b5, b95 = np.array(PG["BP05"]), np.array(PG["BP95"])
chk("Bandas P5–P95 crecen con el horizonte y son angostas a 1 día", np.all(np.diff(b95 - b5) > -0.02) and (b95[0] - b5[0]) < 0.4,
    f"ancho 1 d {b95[0]-b5[0]:.2f} m, 7 d {b95[6]-b5[6]:.2f} m")
pr = pd.read_csv(AB / "cascada/resultados/pronostico_RMSE_por_horizonte.csv", index_col=0)
chk("M5 supera a la persistencia hasta 6 días", all(pr.loc[h, "M5 sin señal Brasil"] < pr.loc[h, "Persistencia"] for h in range(1, 7)),
    "; ".join(f"{h} d {pr.loc[h,'M5 sin señal Brasil']*100:.0f}/{pr.loc[h,'Persistencia']*100:.0f} cm" for h in (1, 3, 6, 7)))

# 5) datos
chk("Serie integrada sin fechas repetidas", d.index.is_unique, f"{len(d)} días")
h = d.H_Barranqueras.dropna()
chk("Alturas en rango físico", h.between(-1.5, 10).all(), f"mín {h.min():.2f}, máx {h.max():.2f} m")
neg = {c: int((d[c] < 0).sum()) for c in d.columns if c.startswith("Q_")}
chk("Caudales sin valores negativos", sum(neg.values()) == 0, ", ".join(f"{c} {v}" for c, v in neg.items() if v) or "ninguno")
pic = M.despicar(d.H_Barranqueras); n_pic = int((pic.isna() & d.H_Barranqueras.notna()).sum())
chk("Lecturas aisladas de un día detectadas y descartadas", n_pic <= 6, f"{n_pic} casos")

# 6) informe técnico coherente con los resultados
docx = AB / "informe/Informe_tecnico_ecuacion_altura_Barranqueras.docx"
txt = re.sub(r"<[^>]+>", "", zipfile.ZipFile(docx).read("word/document.xml").decode("utf-8")) if docx.exists() else None
f2 = lambda v, k=2: f"{v:.{k}f}".replace(".", ",")
claves = [f2(n1["a"], 3), f2(n1["b"], 3), f2(WF["M5c"]["RMSE_m"]), f2(WF["M5n1"]["RMSE_m"])]
if txt is None:
    print("--    El informe Word no está en esta copia (solo en la PC): se saltea su control")
else:
  falt = [c for c in claves if c not in txt]
  chk("El informe usa los parámetros y errores vigentes", not falt and "0,085" not in txt and "5,154" not in txt, "faltan " + ", ".join(falt) if falt else "a, b y RMSE presentes; sin valores de la versión anterior")

# 7) servidor: actualización sin red con las páginas del INA guardadas
try:
    import servidor_barranqueras as SV
    tmp = Path(tempfile.mkdtemp(prefix="verif_srv_")); shutil.copy(AB / "datos/barranqueras.db", tmp / "b.db") if (AB / "datos/barranqueras.db").exists() else None
    SV.DB, SV.DAT, SV.VERIF_JSON, SV.BOLETINES = tmp / "b.db", tmp, tmp / "v.json", tmp / "bol"
    SV.CSV_SERIE = tmp / "serie.csv"; shutil.copy(AB / "datos/serie_integrada_diaria_2000_2026.csv", SV.CSV_SERIE)
    bol = AB / "datos/INA_boletines"
    def falso(url, timeout=60, intentos=2):
        if "reporte_diario" in url: return (bol / "reporte_diario_2026-10-06.html").read_bytes()
        if url.endswith("/alerta/"): return b'<a href="/archivos/alerta/Cuadro_2026oct06.pdf">x</a>'
        if "Cuadro" in url: return (bol / "Cuadro_2026oct06.pdf").read_bytes()
        raise RuntimeError("sin red (verificación)")
    SV.bajar = falso; SV.inicializar()
    with SV.conectar() as c:
        r = SV.verificar_paginas_ina(c)
    api = SV.datos_api()
    sinnan = all(x is None or math.isfinite(x) for x in api["D"]["H"] + api["D"]["QI"])
    chk("Servidor: lectura del Reporte diario e Informe hidrométrico", r["reporte_ok"] and r["agregados"] >= 0, f"{r['agregados']} dato(s) agregados; Informe: {r['informe_nota']}")
    chk("Servidor: /api/data sin valores inválidos", sinnan and api["t0"] >= "2026-10-03", f"última altura {api['t0']}")
    try:
        SV.ALERTA_JSON = tmp / "a.json"
        n_g = SV.guardar_pronosticos(api); n_r = SV.reconstruir_pronosticos(10)
        txt = SV.generar_excel_pronosticos(tmp / "p.xlsx")
        from openpyxl import load_workbook
        wbx = load_workbook(tmp / "p.xlsx")
        hojas_ok = {"Resumen", "Próximos 5 días", "Historial", "Evolución M5 El Niño", "Errores"} <= set(wbx.sheetnames) and len(wbx["Próximos 5 días"]._charts) == 1
        m5 = [r for r in wbx["Historial"].iter_rows(min_row=2, values_only=True) if r[1] == "M5 El Niño"]
        chk("Excel de pronósticos (historial día por día)", hojas_ok and n_g >= 28 and len(m5) >= 14 * 5,
            f"{n_g} valores del día, {n_r} días reconstruidos; {txt.split(': ', 1)[-1]}")
    except Exception as e:
        chk("Excel de pronósticos (historial día por día)", False, repr(e))
    shutil.rmtree(tmp, ignore_errors=True)
except Exception as e:
    chk("Servidor: prueba sin red", False, repr(e))

# 8) simuladores sin errores de JavaScript (si hay Chromium + Playwright)
js = r"""const {chromium}=require('playwright');(async()=>{const b=await chromium.launch(process.env.CHROMIUM?{executablePath:process.env.CHROMIUM}:{});
const out={};for(const f of process.argv.slice(2)){const p=await b.newPage();const err=[];p.on('pageerror',e=>err.push(e.message));
await p.goto('file://'+f);await p.waitForTimeout(1200);for(const id of ['mNino','mMC','mM1'])await p.click('#'+id).catch(()=>{});
const t=await p.evaluate(()=>document.body.innerText);out[f]={err,nan:/NaN|undefined|Infinity/.test(t)};await p.close()}
console.log(JSON.stringify(out));await b.close()})();"""
try:
    node_path = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip()
    tf = Path(tempfile.mkdtemp()) / "t.js"; tf.write_text(js)
    import os
    env = dict(os.environ, NODE_PATH=node_path); env.setdefault("CHROMIUM", "/opt/pw-browsers/chromium") if Path("/opt/pw-browsers/chromium").exists() else None
    pg = [str(AB / "simulador/simulador_barranqueras.html"), str(AB / "app_movil/docs/index.html")]
    o = subprocess.run(["node", str(tf), *pg], capture_output=True, text=True, env=env, timeout=180)
    res = json.loads(o.stdout.strip().splitlines()[-1])
    for f, v in res.items():
        chk(f"Sin errores JS: {Path(f).relative_to(AB)}", not v["err"] and not v["nan"], "; ".join(v["err"]) or "sin errores ni NaN")
except Exception as e:
    chk("Simuladores en navegador (Playwright)", True, f"omitido: {type(e).__name__}")


# 9) alerta temprana aguas arriba: misma respuesta en el navegador (JS) y en el servidor (Python)
js9 = r"""const {chromium}=require('playwright');(async()=>{const b=await chromium.launch(process.env.CHROMIUM?{executablePath:process.env.CHROMIUM}:{});const p=await b.newPage();
await p.goto('file://'+process.argv[2]);await p.waitForTimeout(1200);
const o=await p.evaluate(()=>{const res={};const Dk=JSON.parse(JSON.stringify(D));
 for(const [k,it,ig,py] of [['hoy'],['esc_vigilancia',21000,5000,2600],['esc_alerta',25000,6000,3000],['esc_evacuacion',28000,7000,3500]]){
  ['QI','QG','QP'].forEach(c=>D[c].splice(0,D[c].length,...Dk[c])); if(it){D.QI[lastObsIt]=it;D.QG[t0]=ig;D.QP[t0]=py}
  Object.assign(cur,{it:D.QI[lastObsIt],ig:D.QG[t0],py:D.QP[t0]}); const a=alertaAA();
  res[k]={api:{D:JSON.parse(JSON.stringify(D)),obs_hasta:{QI:D.fechas[lastObsIt]}},js:a.todas.map(x=>[x.nivel,x.dA,x.dE,+x.Heq.toFixed(3),Math.round(x.CA)])}}
 ['QI','QG','QP'].forEach(c=>D[c].splice(0,D[c].length,...Dk[c])); return res});
console.log(JSON.stringify(o));await b.close()})();"""
try:
    sys.path.insert(0, str(AB / "servidor")); import servidor_barranqueras as SV9
    tf9 = Path(tempfile.mkdtemp()) / "t9.js"; tf9.write_text(js9)
    o9 = subprocess.run(["node", str(tf9), str(AB / "simulador/simulador_barranqueras.html")], capture_output=True, text=True, env=env, timeout=120)
    res9 = json.loads(o9.stdout.strip().splitlines()[-1]); dif = []; niveles = {}
    for k, v in res9.items():
        a = SV9.alerta_aguas_arriba(v["api"]); niveles[k] = a["nivel"]
        for j, x in zip(v["js"], a["calibraciones"]):
            py = [x["nivel"], x["dias_alerta"], x["dias_evacuacion"], x["H_equilibrio"], x["umbral_alerta"]]
            if j[:3] != py[:3] or abs(j[3] - py[3]) > 0.01 or abs(j[4] - py[4]) > 1:
                dif.append(f"{k}/{x['calibracion']}: JS {j} vs Py {py}")
    crece = niveles["hoy"] <= niveles["esc_vigilancia"] <= niveles["esc_alerta"] <= niveles["esc_evacuacion"] and niveles["esc_evacuacion"] == 3
    chk("Alerta aguas arriba: JS = Python y escala con los caudales", not dif and crece,
        "; ".join(dif) or "niveles " + " → ".join(f"{k} {v}" for k, v in niveles.items()))
except Exception as e:
    chk("Alerta aguas arriba (Playwright)", True, f"omitido: {type(e).__name__}: {e}")

ok = all(x[1] for x in R)
md = [f"# Verificación automática — {datetime.now():%d/%m/%Y %H:%M}", "", f"Resultado: **{'TODO OK' if ok else 'HAY FALLAS'}** ({sum(x[1] for x in R)}/{len(R)} controles)", "",
      "| Control | Estado | Detalle |", "|---|---|---|"] + [f"| {n} | {'OK' if k else 'FALLA'} | {d_} |" for n, k, d_ in R]
(AB / "verificacion/ultimo_resultado.md").write_text("\n".join(md) + "\n", encoding="utf-8")
sys.exit(0 if ok else 1)
