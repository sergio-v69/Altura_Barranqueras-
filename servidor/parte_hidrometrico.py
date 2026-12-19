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


# ------------------------------------------------------------------ flyer simplificado (para difusión)
def flyer_simple(p, destino):
    """Versión corta: altura del día, estado, qué se espera, recomendación principal, recomendaciones y teléfonos."""
    from PIL import Image, ImageDraw, ImageFont
    A = lambda *a: str(AQUI / "assets_muni" / Path(*a))
    s = 2; W, H = 1080 * s, 1920 * s; P = 50
    WHITE = (255, 255, 255); INK = (22, 33, 52); NAVY = (23, 48, 84); GREEN = (0, 137, 58); DGREY = (67, 64, 65)
    NIVC = {0: (0, 122, 52), 1: (214, 160, 0), 2: (226, 110, 0), 3: (183, 28, 28)}; C = NIVC[p["nivel"]]
    F = lambda w, z: ImageFont.truetype(A("fonts", f"Nunito-{w}.ttf"), int(z * s))
    img = Image.new("RGB", (W, H), (244, 247, 251)); d = ImageDraw.Draw(img)
    T = lambda x, y, t, f, c=INK, a="la": d.text((x * s, y * s), t, font=f, fill=c, anchor=a)
    tw = lambda t, f: d.textlength(t, font=f) / s
    RR = lambda b, r, **k: d.rounded_rectangle(tuple(v * s for v in b), radius=r * s, **k)
    # ---------- fondo: cielo y río ----------
    import math
    for yy in range(0, 760):
        t = yy / 760
        col = (int(40 + 120 * t), int(98 + 110 * t), int(160 + 70 * t)) if yy < 330 else (int(48 + 150 * (t - .43) / .57 * 1.3), int(110 + 120 * (t - .43) / .57), int(160 + 80 * (t - .43) / .57))
        col = tuple(min(255, max(0, c)) for c in col)
        d.rectangle((0, yy * s, W, (yy + 1) * s), fill=col)
    for k in range(9):                                           # ondas del río
        y0 = 360 + k * 46; amp = 6 + k
        pts = [(x * s, (y0 + amp * math.sin(x / 55 + k)) * s) for x in range(0, 1081, 12)]
        d.line(pts, fill=(255, 255, 255, 0) if False else (200, 225, 245), width=int(3 * s))
    for yy in range(640, 820):                                    # funde con el fondo claro
        t = (yy - 640) / 180; base = img.getpixel((10, yy * s))
        d.rectangle((0, yy * s, W, (yy + 1) * s), fill=tuple(int(b + (g - b) * t) for b, g in zip(base, (244, 247, 251))))
    # ---------- encabezado ----------
    for k in range(3):                                            # ícono de ondas
        y0 = 70 + k * 26; pts = [((P + x) * s, (y0 + 8 * math.sin(x / 16)) * s) for x in range(0, 101, 4)]
        d.line(pts, fill=WHITE, width=int(10 * s), joint="curve")
    T(P + 125, 44, "Río Paraná", F(900, 56), WHITE); T(P + 125, 108, "Puerto Barranqueras", F(800, 40), WHITE)
    d0 = date.fromisoformat(p["fecha"]); fecha = f"{DIAS[d0.weekday()].capitalize()} {_dl(p['fecha'])}"
    cx = 1080 - P - max(tw(fecha, F(900, 34)), tw("Prefectura Naval", F(700, 28))) - 70
    RR((cx, 58, cx + 54, 110), 8, outline=WHITE, width=int(5 * s)); d.rectangle((cx * s, 58 * s, (cx + 54) * s, 72 * s), fill=WHITE)
    for dx in (14, 40): d.line(((cx + dx) * s, 48 * s, (cx + dx) * s, 62 * s), fill=WHITE, width=int(5 * s))
    T(cx + 70, 56, fecha, F(900, 34), WHITE); T(cx + 70, 98, "Prefectura Naval", F(700, 28), WHITE)
    # ---------- tarjeta del nivel ----------
    y = 200; RR((P + 40, y, 1080 - P - 40, y + 400), 34, fill=WHITE)
    RR((P + 46, y + 6, 1080 - P - 46, y + 300), 30, fill=C); d.rectangle(((P + 46) * s, (y + 270) * s, (1080 - P - 46) * s, (y + 300) * s), fill=C)
    T(P + 100, y + 26, "Nivel del río", F(900, 52), WHITE)
    T(P + 92, y + 90, fmt(p["altura"]) + " m", F(900, 168), WHITE)
    v = p["variacion_24h"] or 0; ax = 742; ay = y + 160
    if abs(v) >= 0.01:                                            # flecha de subida o bajada
        dn = -1 if v > 0 else 1; tip = ay + dn * 42; base = tip - dn * 36
        d.polygon([(ax * s, tip * s), ((ax - 28) * s, base * s), ((ax + 28) * s, base * s)], fill=WHITE)
        y1, y2 = sorted((base, ay - dn * 42)); d.rectangle(((ax - 10) * s, y1 * s, (ax + 10) * s, y2 * s), fill=WHITE)
    T(888, y + 124, ("+" if v > 0 else "−" if v < 0 else "") + fmt(abs(v)) + " m", F(900, 42), WHITE, "ma"); T(888, y + 176, "en 24 h", F(800, 32), WHITE, "ma")
    ref = (f"Nivel de evacuación: ", fmt(EVAC) + " m") if p["nivel"] >= 2 else ("Nivel de alerta: ", fmt(ALERTA) + " m")
    f1, f2 = F(700, 44), F(900, 52); wt = tw(ref[0], f1) + tw(ref[1], f2)
    T(540 - wt / 2, y + 352, ref[0], f1, INK, "lm"); T(540 - wt / 2 + tw(ref[0], f1), y + 352, ref[1], f2, NAVY, "lm")
    # ---------- banda de estado ----------
    y = 640; ban = {3: "SUPERADO EL NIVEL DE EVACUACIÓN", 2: "SUPERADO EL NIVEL DE ALERTA", 1: "CERCA DEL NIVEL DE ALERTA", 0: "SIN ALERTA POR EL RÍO"}[p["nivel"]]
    RR((P, y, 1080 - P, y + 92), 46, fill=C)
    fb = F(900, 40); wb = tw(ban, fb) + 90; bx = 540 - wb / 2
    tx, ty = bx + 32, y + 46
    d.polygon([(tx * s, (ty - 30) * s), ((tx + 34) * s, (ty + 28) * s), ((tx - 34) * s, (ty + 28) * s)], outline=WHITE, width=int(5 * s))
    d.line((tx * s, (ty - 10) * s, tx * s, (ty + 10) * s), fill=WHITE, width=int(6 * s)); d.ellipse(((tx - 4) * s, (ty + 16) * s, (tx + 4) * s, (ty + 24) * s), fill=WHITE)
    T(bx + 90, y + 46, ban, fb, WHITE, "lm")
    # ---------- qué se espera / recomendación ----------
    y = 760; RR((P, y, 1080 - P, y + 350), 30, fill=(221, 236, 250))
    d.line((540 * s, (y + 40) * s, 540 * s, (y + 310) * s), fill=(160, 190, 220), width=int(3 * s))
    # izquierda
    cx0 = P + 30; RR((cx0, y + 34, cx0 + 46, y + 80), 7, outline=NAVY, width=int(4 * s)); d.rectangle((cx0 * s, (y + 34) * s, (cx0 + 46) * s, (y + 46) * s), fill=NAVY)
    T(cx0 + 62, y + 57, "¿Qué se espera?", F(900, 40), NAVY, "lm")
    dias7 = [q for q in p["modelo"]["dias"] if q["dias"] <= 7]
    pk = max(dias7, key=lambda q: q["m5"]) if dias7 else None; mn = min(dias7, key=lambda q: q["m5"]) if dias7 else None
    h0 = p["altura"]
    if pk and pk["m5"] > h0 + 0.05: txt, obj, sube = ("El río seguirá", "subiendo"), pk, 1
    elif mn and mn["m5"] < h0 - 0.05: txt, obj, sube = ("El río comenzará", "a bajar"), mn, -1
    else: txt, obj, sube = ("El río se", "mantendrá estable"), (dias7[-1] if dias7 else None), 0
    ax0, ay0 = P + 40, y + 200                                    # flecha de tendencia
    pts = [(ax0, ay0 + 40 * sube), (ax0 + 40, ay0 + 10 * sube), (ax0 + 66, ay0 + 24 * sube), (ax0 + 120, ay0 - 40 * sube)]
    d.line([(x * s, yv * s) for x, yv in pts], fill=NAVY, width=int(8 * s), joint="curve")
    ex, ey = pts[-1]; ang = math.atan2(pts[-1][1] - pts[-2][1], pts[-1][0] - pts[-2][0])
    d.polygon([(ex * s + 26 * s * math.cos(ang), ey * s + 26 * s * math.sin(ang)),
               (ex * s + 18 * s * math.cos(ang + 2.3), ey * s + 18 * s * math.sin(ang + 2.3)),
               (ex * s + 18 * s * math.cos(ang - 2.3), ey * s + 18 * s * math.sin(ang - 2.3))], fill=NAVY)
    T(P + 185, y + 120, txt[0], F(800, 36), NAVY); T(P + 185, y + 160, txt[1], F(800, 36), NAVY)
    if obj:
        tv = "≈ " + fmt(round(obj["m5"] * 20) / 20) + " m"; fv = F(900, 44); wv = tw(tv, fv) + 44
        RR((P + 185, y + 216, P + 185 + wv, y + 274), 14, fill=NAVY); T(P + 185 + wv / 2, y + 245, tv, fv, WHITE, "mm")
        T(P + 185, y + 290, f"hacia el {_dl(obj['fecha'])}", F(700, 30), INK)
    # derecha
    hx, hy = 575, y + 40
    d.polygon([(hx * s, (hy + 34) * s), ((hx + 40) * s, hy * s), ((hx + 80) * s, (hy + 34) * s)], outline=NAVY, width=int(6 * s))
    d.rectangle(((hx + 12) * s, (hy + 32) * s, (hx + 68) * s, (hy + 70) * s), outline=NAVY, width=int(6 * s))
    d.rectangle(((hx + 33) * s, (hy + 48) * s, (hx + 47) * s, (hy + 70) * s), fill=NAVY)
    for k in range(2):
        pts = [((hx - 6 + x) * s, (hy + 82 + k * 14 + 4 * math.sin(x / 9)) * s) for x in range(0, 93, 4)]
        d.line(pts, fill=NAVY, width=int(5 * s))
    T(hx + 100, hy + 22, "Recomendación", F(900, 38), NAVY, "lm")
    rec = {3: ("Si vivís en zonas ribereñas", "o fuera de las defensas,", "PREPARATE", "PARA EVACUAR"),
           2: ("Si vivís en zonas ribereñas,", "tené listo tu plan y", "PREPARATE POR SI", "HAY QUE EVACUAR"),
           1: ("El río está cerca del", "nivel de alerta:", "SEGUÍ LOS", "PARTES DIARIOS"),
           0: ("Sin riesgo de desborde", "por ahora:", "SEGUÍ LOS", "PARTES DIARIOS")}[p["nivel"]]
    T(575, y + 140, rec[0], F(700, 28), INK); T(575, y + 176, rec[1], F(700, 28), INK)
    RR((575, y + 222, 1080 - P - 24, y + 320), 22, fill=C)
    T((575 + 1080 - P - 24) / 2, y + 248, rec[2], F(900, 36), WHITE, "mm"); T((575 + 1080 - P - 24) / 2, y + 292, rec[3], F(900, 36), WHITE, "mm")
    # ---------- recomendaciones ----------
    y = 1140; T(P + 10, y, "Recomendaciones", F(900, 38), NAVY); y += 58
    fb, fn = F(900, 28), F(600, 28); maxw = 1080 - 2 * P - 70
    def lineas(b, n):
        out, cur = [], b + " "
        for w in n.split():
            if tw(cur + w, fn) > maxw: out.append(cur.rstrip()); cur = w + " "
            else: cur += w + " "
        return out + [cur.rstrip()]
    for b, n in p["recomendaciones"]:
        ls = lineas(b, n)
        d.ellipse(((P + 14) * s, (y + 8) * s, (P + 34) * s, (y + 28) * s), fill=C)
        for j, t in enumerate(ls):
            if j == 0: T(P + 56, y, b, fb, C); T(P + 56 + tw(b + " ", fb), y, t[len(b) + 1:], fn, INK)
            else: T(P + 56, y, t, fn, INK)
            y += 36
        y += 10
    # ---------- emergencias ----------
    y = max(y + 10, 1560); RR((P, y, 1080 - P, y + 170), 30, fill=(230, 235, 242))
    d.ellipse(((P + 30) * s, (y + 45) * s, (P + 110) * s, (y + 125) * s), fill=NAVY)
    ph = Image.open(A("telefono.png")).convert("L").resize((int(44 * s), int(44 * s)))
    mask = ph.point(lambda v: 255 if v < 160 else 0); img.paste(WHITE, (int((P + 48) * s), int((y + 63) * s)), mask)
    T(P + 130, y + 85, "Emergencias", F(900, 44), NAVY, "lm")
    d.line((470 * s, (y + 40) * s, 470 * s, (y + 130) * s), fill=(150, 160, 175), width=int(3 * s))
    wa = Image.open(A("whatsapp.png")).convert("RGB").resize((int(70 * s), int(66 * s))); img.paste(wa, (int(495 * s), int((y + 30) * s)))
    T(580, y + 46, "362 516 2913", F(900, 46), GREEN, "lm"); T(580, y + 96, "362 529 9957", F(900, 46), GREEN, "lm")
    T(580, y + 140, "Defensa Civil · ResiBot 3624 858825", F(700, 24), INK, "lm")
    # ---------- pie ----------
    y = 1770
    lg = Image.open(A("logo_municipalidad.png")).convert("RGBA"); lh = 110; lw = lg.width * lh / lg.height
    lg = lg.resize((int(lw * s), int(lh * s)), Image.LANCZOS); img.paste(lg, (int((540 - lw / 2) * s), int((y - 10) * s)), lg)
    for x0, x1 in ((P, 540 - lw / 2 - 20), (540 + lw / 2 + 20, 1080 - P)):
        d.line((x0 * s, (y + 45) * s, x1 * s, (y + 45) * s), fill=GREEN, width=int(3 * s))
    g = p["generado"]; T(540, 1898, f"Subsecretaría de Asuntos Hídricos · {g[8:10]}/{g[5:7]} {g[11:16]} h", F(700, 20), DGREY, "mm")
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
