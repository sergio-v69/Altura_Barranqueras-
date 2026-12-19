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
    3: [("Si vivís en zonas ribereñas o fuera de las defensas,", "preparate para evacuar y seguí las indicaciones de Defensa Civil."),
        ("Prepará un bolso", "con documentos, medicamentos, agua, linterna y abrigo."),
        ("Cortá la electricidad", "y el gas antes de dejar la vivienda."),
        ("Ayudá", "a personas mayores, con discapacidad, niñas y niños."),
        ("No camines ni circules", "por zonas inundadas."),
        ("Informate solo", "por los canales oficiales.")],
    2: [("Prepará un plan de evacuación", "y un bolso de emergencia por si el río sigue creciendo."),
        ("Poné en altura", "documentos, electrodomésticos y objetos de valor."),
        ("Si vivís en zonas ribereñas,", "identificá a dónde ir y cómo llegar."),
        ("Seguí los partes", "y las indicaciones de Defensa Civil.")],
    1: [("El río está cerca del nivel de alerta:", "seguí los partes diarios."),
        ("Revisá tu plan familiar", "por si hay que evacuar.")],
    0: [("Sin riesgo de desborde por ahora:", "seguí los partes diarios.")],
}


def _con():
    return sqlite3.connect(S.DB)


def _dl(f):
    d = date.fromisoformat(f); return f"{d.day:02d}/{d.month:02d}"


def construir(api=None):
    api = api or S.datos_api()
    c = _con(); t0 = api["t0"]
    # observado en Barranqueras: últimos 8 días
    filas = c.execute("SELECT fecha, H_Barranqueras FROM serie WHERE H_Barranqueras IS NOT NULL ORDER BY fecha DESC LIMIT 8").fetchall()[::-1]
    origen = dict(c.execute("SELECT fecha, fuente FROM origen WHERE columna='H_Barranqueras'").fetchall()) if \
        c.execute("SELECT name FROM sqlite_master WHERE name='origen'").fetchone() else {}
    obs = [{"fecha": f, "altura": round(h, 2), "fuente": ("Prefectura (lectura)" if "PNA" in origen.get(f, "") else
                                                          "INA, 0 h" if "TabProno" in origen.get(f, "") else "Prefectura vía INA")}
           for f, h in filas]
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
            "fuente_altura": hoy["fuente"], "nivel": nivel, "estado": NIVEL[nivel][0], "estado_texto": NIVEL[nivel][1],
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
    T(P, 180, fmt(p["altura"]) + " m", F(900, 108), HINK)
    T(P, 356, f"{DIAS[d0.weekday()].capitalize()} {_dl(p['fecha'])} · escala de Prefectura Naval", F(700, 28), HINK, "ls")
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
    def eje(y0, alto):
        Yv = lambda v: y0 + alto - (min(max(v, ymin), ymax) - ymin) / (ymax - ymin) * alto
        for v in (ALERTA, EVAC):                       # líneas de alerta y evacuación
            d.line((P * s, Yv(v) * s, (1080 - P) * s, Yv(v) * s), fill=NA if v == ALERTA else RO, width=2 * s)
        a, h = HIST[0]; yy = Yv(h)                      # récord histórico como referencia
        for x0 in range(P, 1080 - P, 22):
            d.line((x0 * s, yy * s, min(x0 + 12, 1080 - P) * s, yy * s), fill=DGREY, width=2 * s)
        return Yv
    # ---------- últimos días ----------
    T(P, y, "Últimos días", F(900, 32)); T(1080 - P, y + 6, "altura medida (m) · líneas: alerta y evacuación", F(700, 20), MUT, "ra"); y += 56
    ob = p["observado"][-7:]; bw = (1080 - 2 * P) / len(ob); alto = 165; Yv = eje(y, alto)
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
    bw = (1080 - 2 * P) / len(dias); alto = 175; Yv = eje(y, alto)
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
        df = date.fromisoformat(q["fecha"]); T(cx, y + alto + 26, f"{DIAC[df.weekday()]} {df.day}", F(700, 20), MUT, "ms")
    y += alto + 36
    # aclaraciones del pronóstico
    RR((P, y, P + 24, y + 24), 6, fill=PAST[3]); T(P + 32, y + 12, "Barra clara: valor central del modelo, con el color de su nivel", F(700, 19), INK, "lm"); y += 27
    d.line(((P + 12) * s, (y + 1) * s, (P + 12) * s, (y + 23) * s), fill=INK, width=3 * s)
    for v in (y + 1, y + 23): d.line(((P + 4) * s, v * s, (P + 20) * s, v * s), fill=INK, width=3 * s)
    T(P + 32, y + 12, "Línea: rango probable del modelo (90 % de los casos entre esos valores)", F(700, 19), INK, "lm"); y += 27
    r = 9; cx0, cy0 = P + 12, y + 12
    d.polygon([(cx0 * s, (cy0 - r) * s), ((cx0 + r) * s, cy0 * s), (cx0 * s, (cy0 + r) * s), ((cx0 - r) * s, cy0 * s)], fill=(23, 64, 140))
    T(P + 32, y + 12, f"Rombo: pronóstico oficial del INA" + (f" del {_dl(p['ina']['emision'])}" if p["ina"]["emision"] else "") + ", con su mínimo y máximo", F(700, 19), INK, "lm"); y += 31
    # referencias históricas
    for x0 in (P, P + 18): d.line((x0 * s, (y + 13) * s, (x0 + 11) * s, (y + 13) * s), fill=DGREY, width=2 * s)
    T(P + 36, y + 12, "Crecidas históricas:", F(900, 21), INK, "lm"); x = P + 36 + tw("Crecidas históricas:", F(900, 21)) + 10
    for a, h in HIST:
        t = f"{a}: {fmt(h)}"; w = tw(t, F(800, 19)) + 20
        RR((x, y, x + w, y + 26), 13, fill=(236, 236, 236)); T(x + w / 2, y + 13, t, F(800, 19), DGREY, "mm"); x += w + 7
    y += 38

    # ---------- recomendaciones ----------
    tit = {3: "NIVEL DE EVACUACIÓN EN BARRANQUERAS", 2: "ALERTA POR CRECIDA DEL RÍO", 1: "VIGILANCIA", 0: "SIN ALERTA POR EL RÍO"}[p["nivel"]]
    recos = [r for k, r in enumerate(p["recomendaciones"]) if not (p["nivel"] == 3 and k in (3, 5))]   # el flyer lleva las 4 principales
    fb, fn = F(900, 25), F(600, 25); maxw = 1080 - 2 * P - 40
    def lineas(b, n):
        out, cur = [], b + " "
        for w in n.split():
            if tw(cur + w, fn) > maxw: out.append(cur.rstrip()); cur = w + " "
            else: cur += w + " "
        return out + [cur.rstrip()]
    ls = [lineas(b, n) for b, n in recos]; alto = 56 + sum(len(l) * 30 + 8 for l in ls) + 8
    RR((P, y, 1080 - P, y + alto), 20, fill=LHEAD); d.rounded_rectangle((P * s, y * s, (1080 - P) * s, (y + 50) * s), radius=20 * s, fill=HEAD)
    d.rectangle((P * s, (y + 30) * s, (1080 - P) * s, (y + 50) * s), fill=HEAD)
    T(540, y + 25, tit, F(900, 28), HINK, "mm"); yy = y + 64
    for (b, n), l in zip(recos, ls):
        for j, t in enumerate(l):
            if j == 0:
                T(P + 20, yy, b, fb, HEAD if p["nivel"] != 1 else (150, 110, 0)); T(P + 20 + tw(b + " ", fb), yy, t[len(b) + 1:], fn)
            else:
                T(P + 20, yy, t, fn)
            yy += 30
        yy += 8
    y += alto + 16
    # ---------- teléfonos (mismo bloque que los partes del SMN) ----------
    cy = min(max(y, 1490), 1500)
    d.rounded_rectangle(((P - 8) * s, cy * s, (1080 - P + 8) * s, (1920 + 40) * s), radius=36 * s, outline=GREEN, width=3 * s)
    t = "Ante cualquier emergencia, contactate a los teléfonos:"; f = F(900, 29)
    T(540, cy + 32, t, f, INK, "mm"); w = tw(t, f); d.line(((540 - w / 2) * s, (cy + 51) * s, (540 + w / 2) * s, (cy + 51) * s), fill=INK, width=2 * s)
    def pegar(nombre, x, yy, h):
        im = Image.open(A(nombre)).convert("RGB"); im = im.resize((int(im.width * h / im.height * s), int(h * s)), Image.LANCZOS); img.paste(im, (int(x * s), int(yy * s)))
    pegar("resibot.png", P + 6, cy + 70, 112); pegar("telefono.png", P + 116, cy + 82, 36)
    T(P + 158, cy + 100, "3624 858825", F(900, 42), GREEN, "lm"); T(P + 120, cy + 140, "Centro de Atención Digital", F(800, 22), GREEN, "lm")
    bx = 556; dx0, dy0 = bx + 8, cy + 66
    d.polygon([(x * s, yv * s) for x, yv in [(dx0 + 32, dy0), (dx0 + 64, dy0 + 58), (dx0, dy0 + 58)]], fill=(41, 171, 226))
    d.ellipse(((dx0 + 15) * s, (dy0 + 24) * s, (dx0 + 49) * s, (dy0 + 55) * s), fill=WHITE); T(dx0 + 32, dy0 + 40, "DC", F(900, 16), (225, 35, 40), "mm")
    T(bx + 84, cy + 78, "DIRECCIÓN GENERAL DE", F(700, 18), DGREY, "lm"); T(bx + 84, cy + 104, "DEFENSA CIVIL", F(900, 28), DGREY, "lm")
    pegar("whatsapp.png", bx + 12, cy + 140, 54); T(bx + 82, cy + 152, "362 516 2913", F(900, 32), GREEN, "lm"); T(bx + 82, cy + 186, "362 529 9957", F(900, 32), GREEN, "lm")
    # ---------- pie gris ----------
    TOP = 1710
    d.rounded_rectangle((0, TOP * s, W, (1920 + 60) * s), radius=60 * s, fill=GREY)
    lg = Image.open(A("logo_municipalidad.png")).convert("RGBA"); lh = 122; lw = lg.width * lh / lg.height
    lg = lg.resize((int(lw * s), int(lh * s)), Image.LANCZOS); img.paste(lg, (int((540 - lw / 2) * s), int((TOP + 12) * s)), lg)
    g = p["generado"]; T(540, 1888, f"Subsecretaría de Asuntos Hídricos · Fuentes: Prefectura Naval, INA · {g[8:10]}/{g[5:7]} {g[11:16]} h", F(700, 20), DGREY, "mm")
    img.resize((1080, 1920), Image.LANCZOS).save(destino)
    return y


if __name__ == "__main__":
    S.inicializar()
    destino = Path(sys.argv[1] if len(sys.argv) > 1 else S.BASE / "docs" / "parte.png")
    p = construir()
    destino.parent.mkdir(parents=True, exist_ok=True)
    (destino.parent / "parte.json").write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    yfin = flyer(p, destino)
    print(f"parte: {p['estado']} · {p['altura']} m del {p['fecha']} → {destino} (contenido hasta y={yfin:.0f})")
