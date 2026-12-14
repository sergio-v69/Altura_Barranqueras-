"""OBSOLETO desde la auditoría del 06/10/2026: usar cascada/actualizar_simuladores.py.
Este script escribiría la versión anterior de la ecuación (con μ, q0 y remanso)."""
import sys
sys.exit("aplicar_a_simuladores.py está obsoleto: usar cascada/actualizar_simuladores.py")
"""Reemplaza la ecuación M1b por la cascada M5 en los simuladores de escritorio (servidor/index.html y simulador/simulador_barranqueras.html)."""
import json, re, sys
from pathlib import Path
import pandas as pd
AB = Path(__file__).resolve().parents[1]
P = json.load(open(AB / "cascada/resultados/parametros_M5_simulador.json"))
m = pd.read_csv(AB / "datos/serie_integrada_diaria_2000_2026.csv", parse_dates=["fecha"], index_col="fecha")
W = pd.read_csv(AB / "cascada/resultados/M5_semanal.csv", parse_dates=["fecha"], index_col="fecha").M5c
sys.path.insert(0, str(AB / "servidor")); import servidor_barranqueras as SV
SV.inicializar(); SEN0 = SV.datos_api()["senales"]

M5JS = ("const M5 = " + json.dumps({"lags": P["lags"], "n1": {k: round(v, 6) for k, v in P["n1"].items()}, "n2": {k: round(v, 6) for k, v in P["n2"].items()},
        "BP05": P["BP05"], "BP95": P["BP95"], "qtmax": P["qtmax"]}) + "; let YOFF = 0;")
SIM = r"""function hq5(qt,qp){qt=Math.max(qt,1000);return M5.n1.a+M5.n1.b*Math.log(qt/1e4)+M5.n1.c*qp/qt}
// M5 en cascada: Itaipú + Iguazú → Yacyretá → Barranqueras (+ Paraguay en remanso)
function simulate(s){
  const QI=D.QI.slice(), QG=D.QG.slice(), QP=D.QP.slice();
  const fi=serie(s.it,cur.it,...RD(s,'It')), fg=serie(s.ig,cur.ig,...RD(s,'Ig')), fp=serie(s.py,cur.py,...RD(s,'Py'));
  QI[t0]=cur.it;
  for(let k=0;k<HZ;k++){QI.push(fi[k]);QG.push(fg[k]);QP.push(fp[k]);}
  const T=QI.length, n1=M5.n1, n2=M5.n2, Lg=M5.lags;
  // nivel 2: Yacyretá ← Itaipú + Iguazú (dos embalses lineales)
  const [a1,b1]=cf(n2.K1), [a2,b2]=cf(n2.K2), O1=new Array(T), O2=new Array(T), Yh=new Array(T);
  const I1=t=>QI[Math.max(0,t-Lg.Itaipu)], I2=t=>QG[Math.max(0,t-Lg.Iguazu)];
  O1[0]=I1(0); O2[0]=I2(0);
  for(let t=1;t<T;t++){O1[t]=a1*I1(t)+a1*I1(t-1)+b1*O1[t-1]; O2[t]=a2*I2(t)+a2*I2(t-1)+b2*O2[t-1];}
  for(let t=0;t<T;t++) Yh[t]=O1[t]+n2.lam*O2[t]+n2.q;
  // Yacyretá observado hasta el último dato; después, último observado + cambio simulado
  const QYo=D.QY||[]; let iy=-1; for(let t=Math.min(t0,QYo.length-1);t>=0;t--) if(QYo[t]!=null){iy=t;break}
  YOFF = iy>=0 ? QYo[iy]-Yh[iy] : 0;
  const QY=new Array(T); for(let t=0;t<T;t++) QY[t]=(t<=iy&&QYo[t]!=null)?QYo[t]:Yh[t]+YOFF;
  // nivel 1: Barranqueras ← Yacyretá (embalse lineal) + Paraguay (remanso)
  const [a3,b3]=cf(n1.K), O3=new Array(T), Qt=new Array(T), H=new Array(T), I3=t=>QY[Math.max(0,t-Lg.Yacyreta)];
  O3[0]=I3(0); for(let t=1;t<T;t++) O3[t]=a3*I3(t)+a3*I3(t-1)+b3*O3[t-1];
  for(let t=0;t<T;t++){Qt[t]=O3[t]+n1.mu*QP[t]+n1.q0; H[t]=hq5(Qt[t],QP[t]);}
  const corr = D.H[t0]-H[t0];
  const Hs=[], lo=[], hi=[];
  for(let k=1;k<=HZ;k++){const h=H[t0+k]+corr, j=Math.min(k,M5.BP05.length)-1; Hs.push(h); lo.push(h+M5.BP05[j]); hi.push(h+M5.BP95[j]);}
  const eqQt = s.it + n2.lam*s.ig + n2.q + YOFF + n1.mu*s.py + n1.q0;
  const Heq = hq5(eqQt, s.py)+corr;
  return {Hs,lo,hi,corr,eqQt,Heq,QtMax:Math.max(...Qt.slice(t0)),QY:QY.slice(t0+1)};
}
"""
EQ = (f"""<div class="eq">Nivel 2  Yacyretá:    Q_Y(t) = Musk[Q_Itaipú(t)], K = {P['n2']['K1']:.2f} d  +  {P['n2']['lam']:.3f}·Musk[Q_Iguazú(t)], K = {P['n2']['K2']:.2f} d  +  {P['n2']['q']:.0f}
Nivel 1  Barranqueras: Q_t(t) = Musk[Q_Y(t−{P['lags']['Yacyreta']})], K = {P['n1']['K']:.2f} d  +  {P['n1']['mu']:.3f}·Q_Paraguay  +  {P['n1']['q0']:.0f}
                       H(t)  = {P['n1']['a']:.3f} + {P['n1']['b']:.3f}·ln(Q_t/10.000) + {P['n1']['c']:.2f}·Q_Paraguay/Q_t + corrección</div>""").replace(".", ",").replace("10,000", "10.000")

def patch(path, desktop_server):
    s = path.read_text(encoding="utf-8")
    def rep(a, b, n=1):
        nonlocal s
        c = s.count(a); assert c == n, (path.name, a[:70], c); s = s.replace(a, b)
    # datos embebidos: Yacyretá efluente
    l = next(x for x in s.split("\n") if x.startswith("let D = ") or x.startswith("const D = "))
    pre = "let D = " if l.startswith("let D = ") else "const D = "
    D = json.loads(l[len(pre):].rstrip(";"))
    D["QY"] = [None if pd.isna(v) else round(float(v)) for v in m.Q_Yacyreta_ef.reindex(pd.to_datetime(D["fechas"])).values]
    s = s.replace(l, pre + json.dumps(D) + ";")
    # constantes y motor
    bp = next(x for x in s.split("\n") if x.startswith("const BP05="))
    if "const M5 = " in s:
        s = re.sub(r"^const M5 = .*$", M5JS, s, flags=re.M)
    else:
        s = s.replace(bp, bp + "\n" + M5JS)
    if "function hq5(" not in s:
        i = s.index("function simulate(s){"); j = s.index("// ---------- generador normal")
        s = s[:i] + SIM + "\n\n" + s[j:]
    rep("const heq=(i,g,p)=>hq(i+P.lambda_Iguazu*g+P.mu_Paraguay*p+P.q0_m3s,p);",
        "const heq=(i,g,p)=>hq5(i+M5.n2.lam*g+M5.n2.q+YOFF+M5.n1.mu*p+M5.n1.q0,p);")
    rep("r.QtMax>D.qtmax*1.02 || r.eqQt>D.qtmax*1.02", "r.QtMax>M5.qtmax*1.02 || r.eqQt>M5.qtmax*1.02")
    s = s.replace("nf.format(Math.round(D.qtmax))", "nf.format(Math.round(M5.qtmax))")
    # textos
    rep("Ecuación M1b recalibrada con datos ONS e INA/PNA hasta 2025.", "Modelo M5 en cascada (Itaipú + Iguazú → Yacyretá → Barranqueras, con remanso del Paraguay), calibrado con datos ONS e INA/PNA hasta 2025.")
    rep("Sin cambios de caudal (M1b)", "Sin cambios de caudal (M5)")
    rep("></i>M1b ecuación mejorada</label>", "></i>M5 cascada Yacyretá</label>")
    rep("Error M1b (P5–P95)", "Error M5 (P5–P95)")
    rep("M1b, M1 y Montecarlo responden a las barras de caudal.", "M5, M1 y Montecarlo responden a las barras de caudal.")
    rep("parts.push('M1b '+fmt(r.Hs[k]))", "parts.push('M5 '+fmt(r.Hs[k]))")
    rep("' · M1b llega el '", "' · M5 llega el '")
    rep("fil.push(['M1b ecuación mejorada (recalibrada)',v,k,r.Hs[6],r.lo[6]+' – '+r.hi[6],'—','0,47 m'])",
        "fil.push(['M5 cascada Yacyretá + Paraguay',v,k,r.Hs[6],r.lo[6]+' – '+r.hi[6],'—','0,43 m'])")
    rep("<p><b>M1b</b> (línea azul) es la ecuación principal.", "<p><b>M5</b> (línea azul) es la ecuación principal: tránsito en cascada Itaipú + Iguazú → Yacyretá → Barranqueras, con el Paraguay inferior en remanso.")
    i = s.index('<div class="eq">'); j = s.index("</div>", i) + 6; s = s[:i] + EQ + s[j:]
    i = s.index('<p style="margin-top:10px">Ecuación M1b (iteración'); j = s.index("</p>", s.index("<p>Validación con recalibración anual", i)) + 4
    s = s[:i] + ('<p style="margin-top:10px">El control directo de Barranqueras es <b>Yacyretá + Paraguay inferior</b>: el modelo usa el caudal de Yacyretá medido hasta hoy y, hacia adelante, el cambio que producen Itaipú y el Iguazú (las barras). Itaipú, Porto Primavera y Jupiá son señales anticipatorias aguas arriba y no se suman dos veces con Yacyretá. Pilcomayo/Bermejo representan el estado del Paraguay: su retardo 0 es fase local y remanso, no un viaje instantáneo.</p>'
                     '<p>Validación con recalibración anual 2019–2026: RMSE <b>0,43 m</b> solo con caudales (M1b 0,47 m; M1 original 0,62 m) y <b>0,30 m</b> con Yacyretá medido. Pronóstico con Yacyretá medido: 9 cm a 1 día, 14 cm a 3 días. Porto Primavera y Jupiá no mejoraron el pronóstico de 1–14 días porque Itaipú regula su descarga; se muestran como señal de alerta temprana. El caudal medido en Puerto Bermejo (serie 35887) no se usa: tiene años en cero (2007–2015) y termina en agosto de 2025.</p>') + s[j:]
    # validación: agregar M5
    l = next(x for x in s.split("\n") if x.startswith("const VX = "))
    VX = json.loads(l[len("const VX = "):].rstrip(";")); VX["M5"] = [None if pd.isna(W.get(pd.Timestamp(f))) else float(W.get(pd.Timestamp(f))) for f in VX["f"]]
    s = s.replace(l, "const VX = " + json.dumps(VX) + ";")
    l = next(x for x in s.split("\n") if x.startswith("const MET = "))
    MET = json.loads(l[len("const MET = "):].rstrip(";")); MET["M5"] = {"RMSE": 0.43, "NSE": 0.88, "sesgo": -0.03}
    s = s.replace(l, "const MET = " + json.dumps(MET) + ";")
    rep("const VM=[['M1','M1 original','--m1'],['M1b','M1b recalibrada','--sim'],", "const VM=[['M1','M1 original','--m1'],['M1b','M1b recalibrada','--base'],['M5','M5 cascada Yacyretá','--sim'],")
    # señales aguas arriba
    if 'id="tblSen"' not in s:
        rep('<div id="warn"></div>', '<div id="warn"></div>\n\n<section class="panel" aria-label="Señales aguas arriba">\n  <h2>Señales aguas arriba (último dato)</h2>\n  <div class="tablewrap"><table class="mt" id="tblSen"></table></div>\n  <p class="hint">Retardos operativos hacia Barranqueras; Barranqueras está prácticamente en fase diaria con Corrientes. Itaipú, Porto Primavera y Jupiá anticipan lo que después llega a Yacyretá.</p>\n</section>')
        rep("function drawCmp(){drawHz();drawPk();drawVal()}",
            "let SEN = " + json.dumps(SEN0, ensure_ascii=False) + ";\n"
            "function drawSen(){const t=document.getElementById('tblSen');if(!t)return;t.innerHTML='<tr><th>Punto / aporte</th><th>Rama</th><th>Último dato</th><th>Fecha</th><th>Retardo operativo</th></tr>'+SEN.map(x=>`<tr><td>${x.n}</td><td>${x.rama}</td><td>${x.n.includes('altura')?fmt(x.v)+' m':nf.format(Math.round(x.v))+' m³/s'}</td><td>${dlabel(x.f)}/${x.f.slice(2,4)}</td><td>${x.lag}</td></tr>`).join('')}\n"
            "function drawCmp(){drawHz();drawPk();drawVal();drawSen()}")
    if desktop_server:
        rep("ML=api.ML||[]; INA=api.INA||[];", "ML=api.ML||[]; INA=api.INA||[]; if(api.senales) SEN=api.senales;")
        rep("M1b, M1 y Montecarlo recalculados.", "M5, M1 y Montecarlo recalculados.")
    path.write_text(s, encoding="utf-8"); print("ok", path)

patch(AB / "servidor/index.html", True)
patch(AB / "simulador/simulador_barranqueras.html", False)
