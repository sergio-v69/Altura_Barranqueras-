"""Parte hidrométrico del puerto Barranqueras: datos (para la app) y flyer 9:16 en el estilo de la Municipalidad de
Resistencia (mismo diseño que los partes de alertas del SMN: Nunito, verde municipal, teléfonos y pie con el logo).
Todos los valores son alturas en la escala de Prefectura Naval del puerto Barranqueras (alerta 6,00 m, evacuación 6,50 m).

  python servidor/parte_hidrometrico.py docs/parte.png      → genera el flyer (y docs/parte.json)
"""
import json, sqlite3, sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import servidor_barranqueras as S  # noqa: E402

ALERTA, EVAC = S.LV_ALERTA, S.LV_EVAC
ZMOP, ZIGN = 41.80, 41.43          # cero de la escala del puerto Barranqueras (tabla del hidrómetro)


def cotas(h):
    return f"{fmt(h + ZMOP)} MOP · {fmt(h + ZIGN)} IGN"
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
DIAC = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
AGUAS_ARRIBA = [("H_Corrientes", "Corrientes", "Paraná"), ("H_ItaIbate", "Itá Ibaté", "Paraná"),
                ("H_Ituzaingo", "Ituzaingó", "Paraná"), ("H_Pilcomayo", "Puerto Pilcomayo", "Paraguay"),
                ("H_Formosa", "Formosa", "Paraguay")]
NIVEL = {0: ("NORMAL", "Por debajo del nivel de alerta"), 1: ("VIGILANCIA", "Cerca del nivel de alerta"),
         2: ("ALERTA", "Supera el nivel de alerta (6,00 m)"), 3: ("EVACUACIÓN", "Supera el nivel de evacuación (6,50 m)")}
# crecidas históricas en la escala de Barranqueras (APA Chaco; récord de 1983 también en CONICET) y la mayor desde 2000
HIST = [("1983", 8.60), ("1905", 8.57), ("1992", 8.25), ("1998", 8.17), ("2016", 7.31)]
RECOS = {
    3: [("Si vivís en zonas ribereñas, bajas o fuera de las defensas,", "preparate para evacuar y seguí las indicaciones de Defensa Civil."),
        ("Prepará un bolso", "con documentos, medicamentos, agua, linterna y abrigo."),
        ("Cortá la electricidad", "y cerrá la garrafa o el tubo de gas antes de dejar la vivienda."),
        ("No dejes a tus mascotas solas:", "si tenés que evacuar, llevalas con vos."),
        ("Ayudá", "a personas mayores, con discapacidad, niñas y niños."),
        ("No camines ni circules", "por zonas inundadas."),
        ("Informate solo", "por los canales oficiales.")],
    2: [("Prepará un plan de evacuación", "y un bolso de emergencia por si el río sigue creciendo."),
        ("Poné en altura", "documentos, electrodomésticos y objetos de valor."),
        ("Si vivís en zonas ribereñas o bajas,", "identificá a dónde ir y cómo llegar."),
        ("Incluí a tus mascotas", "en tu plan: no las dejes solas si hay que evacuar."),
        ("Seguí los partes", "y las indicaciones de Defensa Civil.")],
    1: [("El río está cerca del nivel de alerta:", "seguí los partes diarios."),
        ("Revisá tu plan familiar", "por si hay que evacuar, incluidas tus mascotas.")],
    0: [("Sin riesgo de desborde por ahora:", "seguí los partes diarios.")],
}


def _con():
    return sqlite3.connect(S.DB)


def _dl(f):
    d = date.fromisoformat(f); return f"{d.day:02d}/{d.month:02d}"


def texto_medicion(p, corto=False):
    """«Lunes 21/12 · medición de las 08:00 h» y la fuente del dato."""
    m = p.get("medicion") or {}; d0 = date.fromisoformat(p["fecha"])
    dia = f"{DIAS[d0.weekday()].capitalize()} {_dl(p['fecha'])}"
    if m.get("hora"):
        dia += (f" · dato publicado antes de las {m['hora']} h" if m.get("hora_aprox") else f" · medición de las {m['hora']} h")
    return dia, "Fuente: " + (m.get("fuente_txt") or "Prefectura Naval Argentina, vía INA")



def logos(img, A, s, y0, blanco=False, lh=182, sh=118, gap=44):
    """Pie con el logo de la Municipalidad (alto lh, opcionalmente en blanco) y, a su derecha, el de la Subsecretaría
    de Asuntos Hídricos (alto sh), centrados juntos en 1080 px y alineados al centro vertical."""
    from PIL import Image
    lg = Image.open(A("logo_municipalidad.png")).convert("RGBA")
    if blanco:
        b = Image.new("RGBA", lg.size, (255, 255, 255, 255)); b.putalpha(lg.getchannel("A")); lg = b
    lw = lg.width * lh / lg.height
    sub = Image.open(A("logo_subsecretaria.png")).convert("RGBA"); sw = sub.width * sh / sub.height
    x0 = 540 - (lw + gap + sw) / 2
    lg = lg.resize((int(lw * s), int(lh * s)), Image.LANCZOS); img.paste(lg, (int(x0 * s), int(y0 * s)), lg)
    sub = sub.resize((int(sw * s), int(sh * s)), Image.LANCZOS)
    if blanco:                                             # sobre fondo verde: borde blanco para que la píldora se distinga
        from PIL import ImageDraw
        xs, ys, e = (x0 + lw + gap) * s, (y0 + (lh - sh) / 2) * s, 4 * s
        ImageDraw.Draw(img).rounded_rectangle((xs - e, ys - e, xs + sw * s + e, ys + sh * s + e), radius=(sh / 2) * s + e, fill=(255, 255, 255))
    img.paste(sub, (int((x0 + lw + gap) * s), int((y0 + (lh - sh) / 2) * s)), sub)


def construir(api=None):
    api = api or S.datos_api()
    c = _con(); t0 = api["t0"]
    # observado en Barranqueras: últimos 8 días
    filas = c.execute("SELECT fecha, H_Barranqueras FROM serie WHERE H_Barranqueras IS NOT NULL ORDER BY fecha DESC LIMIT 8").fetchall()[::-1]
    origen = dict(c.execute("SELECT fecha, fuente FROM origen WHERE columna='H_Barranqueras'").fetchall()) if \
        c.execute("SELECT name FROM sqlite_master WHERE name='origen'").fetchone() else {}
    obs = [{"fecha": f, "altura": round(h, 2), "fuente": ("Prefectura (lectura)" if "PNA" in origen.get(f, "") else
                                                          "copernicus.com.ar" if "copernicus" in origen.get(f, "") else
                                                          "carga manual" if origen.get(f, "").startswith("manual") else
                                                          "INA, 0 h" if "TabProno" in origen.get(f, "") else "Prefectura vía INA")}
           for f, h in filas]
    # medición del parte: la primera lectura de la mañana del último día (con su hora y su fuente)
    med = S.medicion_matutina(c, obs[-1]["fecha"])
    if med:
        obs[-1]["altura"] = med["valor"]; obs[-1]["fuente"] = med["fuente_txt"]
    else:
        f_ = obs[-1]["fuente"]
        med = {"fecha": obs[-1]["fecha"], "hora": None, "hora_aprox": False, "valor": obs[-1]["altura"], "fuente": f_,
               "fuente_txt": {"Prefectura vía INA": "Prefectura Naval Argentina, vía INA (valor del día)",
                              "copernicus.com.ar": "Prefectura Naval Argentina, vía copernicus.com.ar",
                              "carga manual": "Prefectura Naval Argentina (carga manual)",
                              "Prefectura (lectura)": "Prefectura Naval Argentina"}.get(f_, f_)}
    hoy = obs[-1]; var = round(obs[-1]["altura"] - obs[-2]["altura"], 2) if len(obs) > 1 else None
    var7 = round(obs[-1]["altura"] - obs[0]["altura"], 2) if len(obs) > 7 else None
    # aguas arriba (contexto)
    arriba = []
    for col, nom, rio in AGUAS_ARRIBA:
        try:
            r = c.execute(f'SELECT fecha, "{col}" FROM serie WHERE "{col}" IS NOT NULL ORDER BY fecha DESC LIMIT 2').fetchall()
            if r: arriba.append({"estacion": nom, "rio": rio, "fecha": r[0][0], "altura": round(r[0][1], 2),
                                 "variacion": round(r[0][1] - r[1][1], 2) if len(r) > 1 else None})
        except Exception:
            pass
    # pronóstico oficial del INA (última emisión, incluye el TabProno)
    emi = c.execute("SELECT MAX(emision) FROM pronostico_ina WHERE estacion='Barranqueras'").fetchone()[0]
    ina = [{"fecha": f, "minimo": lo, "central": me, "maximo": hi} for f, lo, me, hi in c.execute(
        "SELECT fecha, inferior, medio, superior FROM pronostico_ina WHERE estacion='Barranqueras' AND emision=? AND fecha>? ORDER BY fecha",
        (emi, emi)).fetchall()] if emi else []
    # proyección diaria del modelo (caudales del día sostenidos) y machine learning
    aa = S.alerta_aguas_arriba(api) or {}
    cal = (aa.get("peor") or {}).get("calibracion", "El Niño")
    m5 = S.pronostico_m5(api, 10).get("M5 " + cal) or next(iter(S.pronostico_m5(api, 10).values()), [])
    ml = {p["f"]: p["m"] for p in api.get("ML", [])}
    proy = [{"fecha": fe, "dias": k, "m5": round(h, 2), "m5_min": round(lo, 2), "m5_max": round(hi, 2),
             "ml": round(ml[fe], 2) if fe in ml else None} for fe, k, h, lo, hi in m5]
    # estado: observado y lo que viene en 3 días
    h0 = hoy["altura"]; prox3 = [p["m5"] for p in proy[:3]] + [x["central"] for x in ina if (date.fromisoformat(x["fecha"]) - date.fromisoformat(t0)).days <= 3]
    nivel = 3 if h0 >= EVAC else 2 if h0 >= ALERTA else (2 if any(v >= EVAC for v in prox3) else 1 if h0 >= ALERTA - 0.5 or any(v >= ALERTA for v in prox3) else 0)
    pico = max(proy, key=lambda p: p["m5"]) if proy else None
    tend = ("en ascenso" if var and var > 0.02 else "en descenso" if var and var < -0.02 else "estable")
    if proy and nivel >= 2:
        ult = proy[-1]["m5"]
        resumen = (f"El río sigue {'creciendo' if pico['m5'] > h0 + 0.05 else 'alto'}: el modelo proyecta "
                   f"{(fmt(pico['m5']) + ' m')} el {_dl(pico['fecha'])}" + (f" y el INA {(fmt(ina[-1]['central']) + ' m')} el {_dl(ina[-1]['fecha'])}" if ina else "") + ".")
    else:
        resumen = "Sin crecidas importantes previstas en los próximos días."
    return {"puerto": "Barranqueras", "rio": "Paraná", "alerta": ALERTA, "evacuacion": EVAC,
            "generado": datetime.now(timezone(timedelta(hours=-3))).isoformat(timespec="minutes"),
            "fecha": t0, "altura": h0, "variacion_24h": var, "variacion_7d": var7, "tendencia": tend,
            "fuente_altura": hoy["fuente"], "medicion": med, "nivel": nivel, "estado": NIVEL[nivel][0], "estado_texto": NIVEL[nivel][1],
            "sobre_evacuacion": round(h0 - EVAC, 2), "resumen": resumen,
            "observado": obs, "aguas_arriba": arriba, "ina": {"emision": emi, "valores": ina},
            "modelo": {"nombre": f"M5 · calibración {cal}", "dias": proy}, "pico_modelo": pico,
            "recomendaciones": [list(r) for r in RECOS[nivel]], "historicas": [{"anio": a, "altura": h} for a, h in HIST]}


def fmt(v, d=2):
    return f"{v:.{d}f}".replace(".", ",")


# ------------------------------------------------------------------ flyer
def flyer(p, destino):
    from PIL import Image, ImageDraw, ImageFont
    A = lambda *a: str(AQUI / "assets_muni" / Path(*a))
    s = 2; W, H = 1080 * s, 1920 * s
    WHITE = (255, 255, 255); INK = (30, 30, 30); MUT = (95, 95, 95); GREEN = (0, 137, 58); LGREEN = (228, 243, 233)
    GREY = (230, 230, 230); DGREY = (67, 64, 65); NA = (255, 161, 48); RO = (230, 60, 45); AM = (255, 208, 52)
    HEAD = {0: GREEN, 1: AM, 2: NA, 3: RO}[p["nivel"]]; HINK = WHITE if p["nivel"] in (0, 3) else INK
    LHEAD = {0: LGREEN, 1: (255, 246, 214), 2: (255, 236, 212), 3: (252, 226, 222)}[p["nivel"]]
    F = lambda w, z: ImageFont.truetype(A("fonts", f"Nunito-{w}.ttf"), int(z * s))
    img = Image.new("RGB", (W, H), WHITE); d = ImageDraw.Draw(img); P = 60
    T = lambda x, y, t, f, c=INK, a="la": d.text((x * s, y * s), t, font=f, fill=c, anchor=a)
    tw = lambda t, f: d.textlength(t, font=f) / s
    RR = lambda b, r, **k: d.rounded_rectangle(tuple(v * s for v in b), radius=r * s, **k)
    # ---------- encabezado ----------
    HH = 400; R = 150
    d.rectangle((0, 0, W, HH * s), fill=HEAD)
    d.rectangle((0, (HH - R) * s, R * s, HH * s), fill=WHITE); d.pieslice((0, (HH - 2 * R) * s, 2 * R * s, HH * s), 90, 180, fill=HEAD)
    f = F(900, 40); t = "Parte hidrométrico"; RR((P, 44, P + tw(t, f) + 60, 44 + 74), 37, fill=WHITE); T(P + 30, 44 + 37, t, f, HEAD if p["nivel"] != 1 else INK, "lm")
    d0 = date.fromisoformat(p["fecha"])
    T(P, 140, f"Puerto Barranqueras · río Paraná", F(700, 36), HINK)
    T(P, 180, fmt(p["altura"]) + " m", F(900, 108), HINK); T(P + tw(fmt(p["altura"]) + " m", F(900, 108)) + 4, 196, "*", F(900, 56), HINK)
    xa = P + tw(fmt(p["altura"]) + " m", F(900, 108)) + 52                     # cotas equivalentes
    T(xa, 212, "escala del puerto", F(800, 22), HINK); T(xa, 242, f"= {fmt(p['altura'] + ZMOP)} MOP", F(900, 26), HINK)
    T(xa, 274, f"= {fmt(p['altura'] + ZIGN)} IGN", F(900, 26), HINK)
    l1, l2 = texto_medicion(p); T(P, 330, "* " + l1, F(800, 25), HINK, "ls"); T(P + 22, 360, l2, F(700, 21), HINK, "ls")
    # escala hidrométrica en el encabezado (derecha)
    gx, gy0, gy1 = 900, 44, 360; vmin, vmax = 4.0, max(9.0, p["altura"] + 0.8)
    Y = lambda v: gy1 - (v - vmin) / (vmax - vmin) * (gy1 - gy0)
    RR((gx - 6, gy0 - 6, gx + 52, gy1 + 6), 10, fill=WHITE)
    d.rectangle(((gx) * s, Y(min(p["altura"], vmax)) * s, (gx + 46) * s, gy1 * s), fill=(41, 128, 205))
    for v in range(int(vmin), int(vmax) + 1):
        T(gx + 60, Y(v), str(v), F(800, 22), HINK, "lm"); d.line(((gx + 30) * s, Y(v) * s, (gx + 46) * s, Y(v) * s), fill=INK, width=2 * s)
    for v, col, nom in ((ALERTA, NA, "alerta"), (EVAC, RO, "evac.")):
        d.line(((gx - 18) * s, Y(v) * s, (gx + 46) * s, Y(v) * s), fill=col if p["nivel"] < 3 or col != RO else WHITE, width=5 * s)
        T(gx - 24, Y(v), nom, F(800, 18), HINK, "rm")
    # ---------- estado ----------
    y = 424
    T(P, y, p["estado_texto"], F(900, 40)); y += 50
    v = p["variacion_24h"]
    sub = (f"{'Subió' if v and v > 0 else 'Bajó' if v and v < 0 else 'Sin cambios'} {fmt(abs(v))} m en 24 h" if v is not None else "") + \
          (f" · {'+' if p['variacion_7d'] > 0 else '−' if p['variacion_7d'] < 0 else ''}{fmt(abs(p['variacion_7d']))} m en 7 días" if p.get("variacion_7d") is not None else "")
    T(P, y, sub, F(700, 30), HEAD if p["nivel"] != 1 else (150, 110, 0)); y += 52
    # ---------- escala común de los dos gráficos (observado y pronóstico) ----------
    COLS = {0: GREEN, 1: AM, 2: NA, 3: RO}
    PAST = {0: (178, 222, 194), 1: (255, 233, 160), 2: (255, 208, 150), 3: (246, 170, 160)}   # mismos colores, tono claro
    niv = lambda v: 3 if v >= EVAC else 2 if v >= ALERTA else 1 if v >= ALERTA - 0.5 else 0
    vals = [o["altura"] for o in p["observado"][-7:]] + [q["m5_max"] for q in p["modelo"]["dias"]] + \
           [x["maximo"] for x in p["ina"]["valores"]] + [HIST[0][1]]
    ymin = 5.0; ymax = max(vals) + 0.3
    def eje(y0, alto, rotulo=False):
        Yv = lambda v: y0 + alto - (min(max(v, ymin), ymax) - ymin) / (ymax - ymin) * alto
        for v in (ALERTA, EVAC):                       # líneas de alerta y evacuación
            d.line((P * s, Yv(v) * s, (1080 - P) * s, Yv(v) * s), fill=NA if v == ALERTA else RO, width=2 * s)
        a, h = HIST[0]; yy = Yv(h)                      # récord histórico como referencia
        for x0 in range(P, 1080 - P, 22):
            d.line((x0 * s, yy * s, min(x0 + 12, 1080 - P) * s, yy * s), fill=DGREY, width=2 * s)
        if rotulo: T(P, yy - 6, f"récord histórico ({a}): {fmt(h)} m", F(800, 20), DGREY, "ls")
        return Yv
    # ---------- últimos días ----------
    T(P, y, "Últimos días", F(900, 32)); T(1080 - P, y + 6, "altura medida (m) · líneas: alerta y evacuación", F(700, 20), MUT, "ra"); y += 56
    ob = p["observado"][-7:]; bw = (1080 - 2 * P) / len(ob); alto = 290; Yv = eje(y, alto, True)
    for k, o in enumerate(ob):
        x = P + k * bw
        RR((x + 12, Yv(o["altura"]), x + bw - 12, y + alto), 8, fill=COLS[niv(o["altura"])])
        T(x + bw / 2, Yv(o["altura"]) + 28, fmt(o["altura"]), F(900, 24), INK if niv(o["altura"]) == 1 else WHITE, "ms")
        do = date.fromisoformat(o["fecha"]); T(x + bw / 2, y + alto + 26, f"{DIAC[do.weekday()]} {do.day}", F(700, 21), MUT, "ms")
    y += alto + 36
    # referencias de color
    refs = [(GREEN, "Normal", "< 5,50"), (AM, "Vigilancia", "5,50–6,00"), (NA, "Alerta", "6,00–6,50"), (RO, "Evacuación", "≥ 6,50")]
    x = P
    for col, nom, rng in refs:
        RR((x, y, x + 24, y + 24), 6, fill=col); T(x + 32, y + 12, nom, F(800, 20), INK, "lm")
        T(x + 36 + tw(nom, F(800, 20)), y + 12, rng, F(600, 18), MUT, "lm"); x += 240
    y += 44
    # ---------- pronóstico ----------
    T(P, y, "Pronóstico", F(900, 32)); T(1080 - P, y + 6, "modelo M5 e INA (m)", F(700, 20), MUT, "ra"); y += 58
    dias = p["modelo"]["dias"][:10]; ina = {x["fecha"]: x for x in p["ina"]["valores"]}
    bw = (1080 - 2 * P) / len(dias); alto = 310; Yv = eje(y, alto)
    for k, q in enumerate(dias):
        x = P + k * bw; cx = x + bw / 2
        RR((x + 10, Yv(q["m5"]), x + bw - 10, y + alto), 8, fill=PAST[niv(q["m5"])])
        d.line((cx * s, Yv(q["m5_max"]) * s, cx * s, Yv(q["m5_min"]) * s), fill=INK, width=3 * s)          # rango P5–P95
        for v in (q["m5_max"], q["m5_min"]):
            d.line(((cx - 10) * s, Yv(v) * s, (cx + 10) * s, Yv(v) * s), fill=INK, width=3 * s)
        d.line(((x + 14) * s, Yv(q["m5"]) * s, (x + bw - 14) * s, Yv(q["m5"]) * s), fill=COLS[niv(q["m5"])], width=4 * s)
        T(cx, y + alto - 12, fmt(q["m5"]), F(900, 21), INK, "ms")
        if q["fecha"] in ina:                                                                           # INA con su rango
            iv = ina[q["fecha"]]; ix = x + bw - 16
            d.line((ix * s, Yv(iv["maximo"]) * s, ix * s, Yv(iv["minimo"]) * s), fill=(23, 64, 140), width=3 * s)
            r = 9; yc = Yv(iv["central"])
            d.polygon([(ix * s, (yc - r) * s), ((ix + r) * s, yc * s), (ix * s, (yc + r) * s), ((ix - r) * s, yc * s)], fill=(23, 64, 140))
            et = fmt(iv["central"]); fe = F(900, 18); ew = tw(et, fe) + 12                              # valor del INA
            ex1 = min(ix + 4 + ew / 2, 1078); ex0 = ex1 - ew; ey1 = min(Yv(iv["maximo"]), yc - r) - 6
            RR((ex0, ey1 - 26, ex1, ey1), 6, fill=(23, 64, 140)); T((ex0 + ex1) / 2, ey1 - 13, et, fe, WHITE, "mm")
        df = date.fromisoformat(q["fecha"]); T(cx, y + alto + 26, f"{DIAC[df.weekday()]} {df.day}", F(700, 20), MUT, "ms")
    y += alto + 36
    # aclaraciones del pronóstico
    RR((P, y, P + 24, y + 24), 6, fill=PAST[3]); T(P + 32, y + 12, "Barra clara: valor central del modelo, con el color de su nivel", F(700, 19), INK, "lm"); y += 27
    d.line(((P + 12) * s, (y + 1) * s, (P + 12) * s, (y + 23) * s), fill=INK, width=3 * s)
    for v in (y + 1, y + 23): d.line(((P + 4) * s, v * s, (P + 20) * s, v * s), fill=INK, width=3 * s)
    T(P + 32, y + 12, "Línea: rango probable del modelo (90 % de los casos entre esos valores)", F(700, 19), INK, "lm"); y += 27
    r = 9; cx0, cy0 = P + 12, y + 12
    d.polygon([(cx0 * s, (cy0 - r) * s), ((cx0 + r) * s, cy0 * s), (cx0 * s, (cy0 + r) * s), ((cx0 - r) * s, cy0 * s)], fill=(23, 64, 140))
    T(P + 32, y + 12, f"Rombo y recuadro azul: pronóstico oficial del INA" + (f" del {_dl(p['ina']['emision'])}" if p["ina"]["emision"] else "") + ", con su mínimo y máximo", F(700, 19), INK, "lm"); y += 31
    # referencias históricas
    for x0 in (P, P + 18): d.line((x0 * s, (y + 13) * s, (x0 + 11) * s, (y + 13) * s), fill=DGREY, width=2 * s)
    T(P + 36, y + 12, "Crecidas históricas:", F(900, 21), INK, "lm"); x = P + 36 + tw("Crecidas históricas:", F(900, 21)) + 10
    for a, h in HIST:
        t = f"{a}: {fmt(h)}"; w = tw(t, F(800, 19)) + 20
        RR((x, y, x + w, y + 26), 13, fill=(236, 236, 236)); T(x + w / 2, y + 13, t, F(800, 19), DGREY, "mm"); x += w + 7
    y += 38

    # ---------- teléfonos (mismo bloque que los partes del SMN) ----------
    cy = min(max(y, 1490), 1500)
    d.rounded_rectangle(((P - 8) * s, cy * s, (1080 - P + 8) * s, (1920 + 40) * s), radius=36 * s, outline=GREEN, width=3 * s)
    t = "Ante cualquier emergencia, contactate a los teléfonos:"; f = F(900, 29)
    T(540, cy + 32, t, f, INK, "mm"); w = tw(t, f); d.line(((540 - w / 2) * s, (cy + 51) * s, (540 + w / 2) * s, (cy + 51) * s), fill=INK, width=2 * s)
    def pegar(nombre, x, yy, h):
        im = Image.open(A(nombre)).convert("RGB"); im = im.resize((int(im.width * h / im.height * s), int(h * s)), Image.LANCZOS); img.paste(im, (int(x * s), int(yy * s)))
    pegar("resibot.png", P + 10, cy + 66, 92); pegar("telefono.png", P + 104, cy + 76, 30)
    T(P + 140, cy + 91, "3624 858825", F(900, 32), GREEN, "lm"); T(P + 104, cy + 124, "Centro de Atención Digital", F(800, 20), GREEN, "lm")
    bx = 556; dx0, dy0 = bx + 8, cy + 64
    d.polygon([(x * s, yv * s) for x, yv in [(dx0 + 27, dy0), (dx0 + 54, dy0 + 49), (dx0, dy0 + 49)]], fill=(41, 171, 226))
    d.ellipse(((dx0 + 13) * s, (dy0 + 20) * s, (dx0 + 41) * s, (dy0 + 46) * s), fill=WHITE); T(dx0 + 27, dy0 + 33, "DC", F(900, 13), (225, 35, 40), "mm")
    T(bx + 74, cy + 74, "DIRECCIÓN GENERAL DE", F(700, 16), DGREY, "lm"); T(bx + 74, cy + 96, "DEFENSA CIVIL", F(900, 24), DGREY, "lm")
    pegar("whatsapp.png", bx + 12, cy + 124, 44); T(bx + 70, cy + 132, "362 516 2913", F(900, 26), GREEN, "lm"); T(bx + 70, cy + 160, "362 529 9957", F(900, 26), GREEN, "lm")
    # ---------- pie gris ----------
    TOP = 1686
    d.rounded_rectangle((0, TOP * s, W, (1920 + 60) * s), radius=60 * s, fill=GREY)
    logos(img, A, s, TOP + 8)
    img.resize((1080, 1920), Image.LANCZOS).save(destino)
    return y


# ------------------------------------------------------------------ flyer simplificado (para difusión)
# Diseño de las placas de la Municipalidad de Resistencia (p. ej. «Recomendaciones para los días de lluvia»):
# fondo gris claro con borde de nube, títulos en Montserrat negrita cursiva, panel verde con tarjeta blanca
# de bordes amarillo y celeste, íconos de línea grises con texto verde, barra blanca de Defensa Civil y logo blanco.
RECO_ICONO = {"Si vivís en zonas ribereñas, bajas o fuera de las defensas,": "casa", "No dejes a tus mascotas solas:": "mascota",
              "Incluí a tus mascotas": "mascota", "Si vivís en zonas ribereñas o bajas,": "casa", "Prepará un bolso": "bolso",
              "Cortá la electricidad": "enchufe", "Ayudá": "personas", "No camines ni circules": "anegada",
              "Informate solo": "celular", "Prepará un plan de evacuación": "bolso", "Poné en altura": "casa",
              "Si vivís en zonas ribereñas,": "casa", "Seguí los partes": "celular",
              "El río está cerca del nivel de alerta:": "celular", "Revisá tu plan familiar": "personas",
              "Sin riesgo de desborde por ahora:": "celular"}


def flyer_simple(p, destino):
    import math
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    A = lambda *a: str(AQUI / "assets_muni" / Path(*a))
    s = 2; W, H = 1080 * s, 1920 * s
    BG = (241, 241, 241); WHITE = (255, 255, 255); G1 = (0, 146, 63); G2 = (0, 107, 52); GT = (26, 148, 71)
    GRIS = (77, 77, 77); ICO = (90, 90, 90); AMA = (246, 196, 72); CEL = (110, 190, 228)
    ROJO = (200, 30, 35); NIVC = {0: G1, 1: (214, 160, 0), 2: (226, 110, 0), 3: ROJO}; C = NIVC[p["nivel"]]
    def M(w, z, it=False):
        f = ImageFont.truetype(A("fonts", "Montserrat-Italic-VF.ttf" if it else "Montserrat-VF.ttf"), int(z * s)); f.set_variation_by_axes([w]); return f
    img = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(img)
    T = lambda x, y, t, f, c=GRIS, a="la": d.text((x * s, y * s), t, font=f, fill=c, anchor=a)
    tw = lambda t, f: d.textlength(t, font=f) / s
    RR = lambda b, r, **k: d.rounded_rectangle(tuple(v * s for v in b), radius=r * s, **k)
    # ---------- panel verde (degradé) ----------
    top = 330
    for yy in range(top, 1920):
        t = (yy - top) / (1920 - top); d.rectangle((0, yy * s, W, (yy + 1) * s), fill=tuple(int(a + (b - a) * t) for a, b in zip(G1, G2)))
    # ---------- tarjeta blanca con bordes amarillo y celeste ----------
    cx0, cy0, cx1, cy1 = 58, 300, 1022, 1478
    RR((cx0 + 14, cy0, cx1 + 14, cy1 + 14), 46, outline=CEL, width=int(4 * s))
    RR((cx0 + 7, cy0, cx1 + 7, cy1 + 7), 46, outline=AMA, width=int(4 * s))
    RR((cx0, cy0 - 40, cx1, cy1), 46, fill=WHITE)
    # ---------- encabezado gris con borde de nube ----------
    d.rectangle((0, 0, W, 300 * s), fill=BG)
    for k in range(-1, 12):
        cx = k * 104 + 40; r = 72 if k % 2 else 60
        d.ellipse(((cx - r) * s, (300 - r - 6) * s, (cx + r) * s, (300 + r - 34) * s), fill=BG)
    # sombra suave de la nube
    sh = Image.new("L", (W, H), 0); sd = ImageDraw.Draw(sh)
    for k in range(-1, 12):
        cx = k * 104 + 40; r = 72 if k % 2 else 60
        sd.ellipse(((cx - r) * s, (300 - r + 2) * s, (cx + r) * s, (300 + r - 26) * s), fill=60)
    sh = sh.filter(ImageFilter.GaussianBlur(8 * s)); base = img.copy(); dark = Image.new("RGB", (W, H), (150, 150, 150))
    img.paste(Image.composite(dark, base, sh), (0, 0)); d = ImageDraw.Draw(img)
    T_ = lambda *a, **k: None
    d.rectangle((0, 0, W, 296 * s), fill=BG)
    for k in range(-1, 12):
        cx = k * 104 + 40; r = 72 if k % 2 else 60
        d.ellipse(((cx - r) * s, (300 - r - 6) * s, (cx + r) * s, (300 + r - 34) * s), fill=BG)
    # ícono: casa con agua (colores del paraguas de la placa oficial)
    ix, iy = 205, 150
    d.polygon([((ix - 105) * s, (iy - 10) * s), (ix * s, (iy - 100) * s), ((ix + 105) * s, (iy - 10) * s)], fill=(236, 88, 64))
    d.rectangle(((ix - 75) * s, (iy - 14) * s, (ix + 75) * s, (iy + 70) * s), fill=WHITE, outline=(48, 60, 78), width=int(6 * s))
    d.rectangle(((ix - 22) * s, (iy + 14) * s, (ix + 22) * s, (iy + 70) * s), fill=(48, 60, 78))
    for k, col in enumerate([(70, 160, 220), (120, 195, 240)]):
        pts = [((ix - 120 + x) * s, (iy + 62 + k * 22 + 9 * math.sin(x / 14)) * s) for x in range(0, 241, 4)]
        d.line(pts, fill=col, width=int(12 * s))
    for (dx, dy, r) in [(-70, -95, 13), (95, -80, 11)]:
        cx, cy = ix + dx, iy + dy
        d.polygon([(cx * s, (cy - r * 1.9) * s), ((cx - r * .9) * s, (cy - r * .2) * s), ((cx + r * .9) * s, (cy - r * .2) * s)], fill=(70, 160, 220))
        d.ellipse(((cx - r) * s, (cy - r) * s, (cx + r) * s, (cy + r) * s), fill=(70, 160, 220))
    T(370, 40, "PARTE DEL", M(500, 44, True), GRIS)
    T(370, 86, "RÍO PARANÁ", M(900, 76, True), GRIS)
    T(370, 172, "EN EL PUERTO DE", M(700, 38, True), GRIS)
    T(370, 214, "BARRANQUERAS", M(900, 54, True), GRIS)
    # ---------- nivel del río ----------
    d0 = date.fromisoformat(p["fecha"]); y = 330
    y += 8
    RR((170, y - 8, 910, y + 272), 30, fill=C)                      # recuadro de la altura, color del nivel
    T(540, y + 6, "Nivel del río", M(800, 36, True), WHITE, "ma"); y += 50
    num = fmt(p["altura"]) + " m"; fN = M(900, 118, True); wn = tw(num, fN)
    v = p["variacion_24h"] or 0; var = ("+" if v > 0 else "−" if v < 0 else "") + fmt(abs(v)) + " m"
    fV = M(800, 34); wv = max(tw(var, fV), tw("en 24 h", M(600, 26))) + 60; x0 = 540 - (wn + 46 + wv) / 2
    T(x0, y - 6, num, fN, WHITE); T(x0 + wn + 4, y + 6, "*", M(900, 56, True), WHITE)
    ax = x0 + wn + 62; ay = y + 70
    if abs(v) >= 0.01:
        dn = -1 if v > 0 else 1; tip = ay + dn * 28; bs = tip - dn * 25
        d.polygon([(ax * s, tip * s), ((ax - 18) * s, bs * s), ((ax + 18) * s, bs * s)], fill=WHITE)
        y1, y2 = sorted((bs, ay - dn * 30)); d.rectangle(((ax - 7) * s, y1 * s, (ax + 7) * s, y2 * s), fill=WHITE)
    T(ax + 30, y + 44, var, fV, WHITE); T(ax + 30, y + 84, "en 24 h", M(600, 26), WHITE)
    T(540, y + 128, "escala del puerto = " + cotas(p["altura"]), M(700, 22), WHITE, "ma"); y += 168
    l1, l2 = texto_medicion(p)                                        # aclaración del asterisco, dentro del recuadro
    T(540, y - 2, "* " + l1, M(700, 22), WHITE, "ma"); T(540, y + 26, l2, M(500, 18), WHITE, "ma"); y += 68
    # banda de estado
    ban = {3: f"SUPERÓ EL NIVEL DE EVACUACIÓN ({fmt(EVAC)} m)", 2: f"SUPERÓ EL NIVEL DE ALERTA ({fmt(ALERTA)} m)",
           1: f"CERCA DEL NIVEL DE ALERTA ({fmt(ALERTA)} m)", 0: f"SIN ALERTA · ALERTA A LOS {fmt(ALERTA)} m"}[p["nivel"]]
    fB = M(900, 32, True); wb = min(tw(ban, fB) + 70, 900)
    RR((540 - wb / 2, y, 540 + wb / 2, y + 66), 33, fill=WHITE, outline=C, width=int(5 * s)); T(540, y + 33, ban, fB, C, "mm"); y += 86
    # qué se espera
    dias7 = [q for q in p["modelo"]["dias"] if q["dias"] <= 7]; h0 = p["altura"]
    pk = max(dias7, key=lambda q: q["m5"]) if dias7 else None; mn = min(dias7, key=lambda q: q["m5"]) if dias7 else None
    if pk and pk["m5"] > h0 + 0.05: frase, obj = "El río seguirá subiendo", pk
    elif mn and mn["m5"] < h0 - 0.05: frase, obj = "El río comenzará a bajar", mn
    else: frase, obj = "El río se mantendrá estable", (dias7[-1] if dias7 else None)
    RR((110, y, 970, y + 96), 22, fill=(232, 244, 236))
    T(140, y + 48, "¿Qué se espera?", M(900, 32, True), GT, "lm")
    if obj:
        T(470, y + 30, frase, M(700, 28), GRIS, "lm")
        T(470, y + 68, f"≈ {fmt(round(obj['m5'] * 20) / 20)} m hacia el {_dl(obj['fecha'])}", M(800, 30), GRIS, "lm")
    y += 122
    d.line((150 * s, y * s, 930 * s, y * s), fill=(215, 215, 215), width=int(3 * s)); y += 26
    # ---------- recomendaciones con íconos de línea ----------
    def icono(nombre, x, yv, tam=92):
        tam0 = tam; tam = 92                                   # se dibuja en 92 y se escala al tamaño pedido
        q = Image.new("L", (int(tam * s), int(tam * s)), 0); qd = ImageDraw.Draw(q); L = lambda *pts, w=5: qd.line([(a * s, b * s) for a, b in pts], fill=255, width=int(w * s), joint="curve")
        if nombre in ("casa", "enchufe", "anegada"):
            m = Image.open(A("iconos", nombre + ".png")).getchannel("A").resize(q.size, Image.LANCZOS); q = m
        elif nombre == "bolso":
            qd.rounded_rectangle((18 * s, 30 * s, 74 * s, 84 * s), radius=10 * s, outline=255, width=int(5 * s))
            qd.arc((32 * s, 12 * s, 60 * s, 44 * s), 180, 360, fill=255, width=int(5 * s)); L((18, 52), (74, 52)); L((40, 52), (40, 62)); L((52, 52), (52, 62))
        elif nombre == "personas":
            for cx, r, h in ((32, 11, 0), (62, 9, 8)):
                qd.ellipse(((cx - r) * s, (20 + h) * s, (cx + r) * s, (20 + h + 2 * r) * s), outline=255, width=int(5 * s))
                qd.arc(((cx - r - 12) * s, (44 + h) * s, (cx + r + 12) * s, (100 + h) * s), 180, 360, fill=255, width=int(5 * s))
            L((14, 72), (84, 72))
        elif nombre == "mascota":
            qd.ellipse((30 * s, 44 * s, 64 * s, 76 * s), outline=255, width=int(5 * s))
            for cx, cy in ((20, 38), (36, 20), (58, 20), (74, 38)):
                qd.ellipse(((cx - 8) * s, (cy - 10) * s, (cx + 8) * s, (cy + 10) * s), outline=255, width=int(5 * s))
        elif nombre == "celular":
            qd.rounded_rectangle((26 * s, 10 * s, 66 * s, 84 * s), radius=8 * s, outline=255, width=int(5 * s)); L((40, 74), (52, 74))
            for k in range(3): qd.arc(((60 + 6 * k) * s, (30 - 6 * k) * s, (84 + 6 * k) * s, (54 + 6 * k) * s), 300, 60, fill=255, width=int(4 * s))
        q = q.resize((int(tam0 * s), int(tam0 * s)), Image.LANCZOS)
        img.paste(Image.new("RGB", q.size, ICO), (int(x * s), int(yv * s)), q)
    fb, fn = M(800, 29), M(500, 29); maxw = 1000 - 245; LH = 35
    for b, n in p["recomendaciones"]:
        toks = [(w, 1) for w in b.split()] + [(w, 0) for w in n.split()]; lineas, cur, ancho = [], [], 0
        for w, bo in toks:
            ww = tw(w + " ", fb if bo else fn)
            if cur and ancho + ww > maxw: lineas.append(cur); cur, ancho = [], 0
            cur.append((w, bo)); ancho += ww
        lineas.append(cur)
        alto = max(72, len(lineas) * LH + 6); icono(RECO_ICONO.get(b, "celular"), 128, y + (alto - 72) / 2, 72)
        ty = y + alto / 2 - len(lineas) * LH / 2
        for ln in lineas:
            x = 250
            for w, bo in ln:
                f = fb if bo else fn; T(x, ty, w, f, GT); x += tw(w + " ", f)
            ty += LH
        y += alto + 6
    cy1 = y + 24
    # ---------- barra de contactos: Defensa Civil y Centro de Atención Digital ----------
    by = 1510
    RR((-40, by + 8, 1050, by + 208), 70, fill=(0, 90, 44))
    RR((-40, by, 1040, by + 200), 70, fill=WHITE)
    # mismo formato que el informe hidrométrico: título subrayado, ResiBot a la izquierda y Defensa Civil a la derecha
    t = "Ante cualquier emergencia, contactate a los teléfonos:"; f = M(800, 28)
    T(540, by + 32, t, f, GRIS, "mm"); w = tw(t, f); d.line(((540 - w / 2) * s, (by + 52) * s, (540 + w / 2) * s, (by + 52) * s), fill=GRIS, width=int(2 * s))
    def pegar(nombre, x, yy, h):
        im = Image.open(A(nombre)).convert("RGB"); im = im.resize((int(im.width * h / im.height * s), int(h * s)), Image.LANCZOS); img.paste(im, (int(x * s), int(yy * s)))
    P = 60
    pegar("resibot.png", P + 10, by + 66, 92); pegar("telefono.png", P + 104, by + 76, 30)
    T(P + 140, by + 91, "3624 858825", M(800, 32), GT, "lm"); T(P + 104, by + 124, "Centro de Atención Digital", M(700, 20), GT, "lm")
    bx = 556; dx0, dy0 = bx + 8, by + 64
    d.polygon([(x * s, yv * s) for x, yv in [(dx0 + 27, dy0), (dx0 + 54, dy0 + 49), (dx0, dy0 + 49)]], fill=(41, 171, 226))
    d.ellipse(((dx0 + 13) * s, (dy0 + 20) * s, (dx0 + 41) * s, (dy0 + 46) * s), fill=WHITE); T(dx0 + 27, dy0 + 33, "DC", M(900, 13), (225, 35, 40), "mm")
    T(bx + 74, by + 74, "DIRECCIÓN GENERAL DE", M(600, 16), GRIS, "lm"); T(bx + 74, by + 96, "DEFENSA CIVIL", M(800, 24), GRIS, "lm")
    pegar("whatsapp.png", bx + 12, by + 124, 44); T(bx + 70, by + 132, "362 516 2913", M(800, 26), GT, "lm"); T(bx + 70, by + 160, "362 529 9957", M(800, 26), GT, "lm")
    # ---------- logo blanco ----------
    logos(img, A, s, by + 212, blanco=True)
    img.resize((1080, 1920), Image.LANCZOS).save(destino)
    return y


if __name__ == "__main__":
    S.inicializar()
    destino = Path(sys.argv[1] if len(sys.argv) > 1 else S.BASE / "docs" / "parte.png")
    p = construir()
    destino.parent.mkdir(parents=True, exist_ok=True)
    (destino.parent / "parte.json").write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    yfin = flyer(p, destino)
    flyer_simple(p, destino.with_name("parte_simple.png"))
    print(f"parte: {p['estado']} · {p['altura']} m del {p['fecha']} → {destino} (contenido hasta y={yfin:.0f})")
