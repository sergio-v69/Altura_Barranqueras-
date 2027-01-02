"""Flyer «Estado del cierre del Canal 16» (defensa provisoria de Av. Lynch Arribálzaga), en el estilo de los partes de la
Municipalidad de Resistencia: niveles medidos del lado del río Paraná y del lado defendido, y la altura del puerto
Barranqueras de los últimos días. Todas las alturas van referidas a la escala del puerto Barranqueras
(cero 41,80 MOP = 41,43 IGN); a la derecha del gráfico, la cota MOP.

  python servidor/flyer_canal16.py docs/canal16.png      → genera el flyer (y docs/canal16.json)
"""
import csv, json, sqlite3, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

AQUI = Path(__file__).resolve().parent
BASE = AQUI.parent
sys.path.insert(0, str(AQUI))
import servidor_barranqueras as S  # noqa: E402

CERO_MOP = 41.80          # cero de la escala de Barranqueras
CERO_IGN = 41.43
DIAS = 5                  # días que muestra el gráfico
DIAC = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
TZ = timezone(timedelta(hours=-3))


def _t(f, h):
    return datetime.fromisoformat(f"{f}T{(h or '12:00').strip()[:5]}")


def datos(ahora=None):
    ahora = ahora or datetime.now(TZ).replace(tzinfo=None)
    rio, dfd = [], []
    for r in csv.DictReader((BASE / "datos" / "canal16_escala.csv").open(encoding="utf-8")):
        rio.append((_t(r["fecha"], r["hora"]), float(r["altura_barranqueras"])))
    f = BASE / "datos" / "canal16_defendido.csv"
    if f.exists():
        for r in csv.DictReader(f.open(encoding="utf-8")):
            dfd.append((_t(r["fecha"], r["hora"]), round(float(r["cota_mop"]) - CERO_MOP, 2)))
    rio.sort(); dfd.sort()
    fin = max([x[0] for x in rio + dfd] + [ahora - timedelta(days=1)])
    ini = fin - timedelta(days=DIAS)
    puerto = []
    with sqlite3.connect(S.DB) as c:
        try:
            for fe, ho, v in c.execute("SELECT fecha, hora, valor FROM lecturas WHERE columna='H_Barranqueras' "
                                       "AND hora NOT LIKE '~%' AND fecha>=?", ((ini - timedelta(days=1)).date().isoformat(),)):
                t = _t(fe, ho)
                if t <= ahora:                             # descarta lecturas con fecha/hora futura (error de la fuente)
                    puerto.append((t, v))
        except sqlite3.OperationalError:
            pass
        if not puerto:                                     # sin lecturas con hora: valores diarios
            for fe, v in c.execute("SELECT fecha, H_Barranqueras FROM serie WHERE H_Barranqueras IS NOT NULL AND fecha>=?",
                                   ((ini - timedelta(days=1)).date().isoformat(),)):
                puerto.append((_t(fe, "12:00"), v))
    puerto = sorted(dict(puerto).items())
    lluvia = []
    fl = BASE / "datos" / "lluvia_canal16.csv"
    if fl.exists():
        for r in csv.DictReader(fl.open(encoding="utf-8")):
            if (r.get("mm") or "").strip():
                lluvia.append((_t(r["fecha"], "12:00"), float(r["mm"])))
    return {"ini": ini, "fin": fin, "rio": rio, "def": dfd, "puerto": puerto, "lluvia": lluvia}


def interp(serie, t, tol=36):
    """Valor de la serie a la hora t: interpolado entre lecturas, o la más cercana dentro de ±tol horas."""
    for (t1, v1), (t2, v2) in zip(serie, serie[1:]):
        if t1 <= t <= t2:
            return v1 + (v2 - v1) * ((t - t1).total_seconds() / (t2 - t1).total_seconds()) if t2 > t1 else v1
    if serie:
        tt, vv = min(serie, key=lambda x: abs((x[0] - t).total_seconds()))
        if abs((tt - t).total_seconds()) <= tol * 3600:
            return vv
    return None


def fmt(v, d=2):
    return "–" if v is None else f"{v:.{d}f}".replace(".", ",")


def hl(t):
    return f"{DIAC[t.weekday()]} {t.day:02d}/{t.month:02d} {t:%H:%M} h"


def flyer(D, destino):
    from PIL import Image, ImageDraw, ImageFont
    A = lambda *a: str(AQUI / "assets_muni" / Path(*a))
    s = 2; W, H = 1080 * s, 1920 * s
    WHITE = (255, 255, 255); INK = (30, 30, 30); MUT = (95, 95, 95); GREEN = (0, 137, 58); LGREEN = (228, 243, 233)
    GREY = (230, 230, 230); DGREY = (67, 64, 65); GRID = (226, 226, 226)
    C_RIO = (230, 126, 34); C_DEF = (41, 128, 205); C_PTO = (90, 90, 90)
    F = lambda w, z: ImageFont.truetype(A("fonts", f"Nunito-{w}.ttf"), int(z * s))
    img = Image.new("RGB", (W, H), WHITE); d = ImageDraw.Draw(img); P = 60
    T = lambda x, y, t, f, c=INK, a="la": d.text((x * s, y * s), t, font=f, fill=c, anchor=a)
    tw = lambda t, f: d.textlength(t, font=f) / s
    RR = lambda b, r, **k: d.rounded_rectangle(tuple(v * s for v in b), radius=r * s, **k)
    L = lambda pts, c, w: d.line([(x * s, y * s) for x, y in pts], fill=c, width=int(w * s), joint="curve")

    rio, dfd, pto = D["rio"], D["def"], D["puerto"]
    ur, ud = rio[-1], dfd[-1] if dfd else None
    # ---------- encabezado ----------
    HH = 360; R = 150
    d.rectangle((0, 0, W, HH * s), fill=GREEN)
    d.rectangle((0, (HH - R) * s, R * s, HH * s), fill=WHITE); d.pieslice((0, (HH - 2 * R) * s, 2 * R * s, HH * s), 90, 180, fill=GREEN)
    # títulos al estilo de los flyers municipales (Montserrat blanca, línea chica arriba y título grande)
    def M(w, z):
        f = ImageFont.truetype(A("fonts", "Montserrat-VF.ttf"), int(z * s)); f.set_variation_by_axes([w]); return f
    T(P, 70, "ESTADO DEL CIERRE", M(600, 34), WHITE, "ls")
    T(P, 162, "CANAL 16", M(800, 96), WHITE, "ls")
    T(P, 222, "AV. LYNCH ARRIBÁLZAGA", M(800, 44), WHITE, "ls")
    emb = A("emblema_estacion_bombeo.png")                                       # ilustración: la estación de bombeo
    if Path(emb).exists():
        eb = Image.open(emb).convert("RGBA"); lw_ = 350; lx, ly = 1080 - lw_ - 14, 6
        eb = eb.resize((int(lw_ * s), int(lw_ * s)), Image.LANCZOS); img.paste(eb, (int(lx * s), int(ly * s)), eb)
    up = D["puerto"][-1] if D["puerto"] else None
    def valores(by, oscuro):
        # tres indicadores
        cajas = [("Lado río Paraná", ur[1], ur[0], C_RIO), ("Lado defendido", ud[1] if ud else None, ud[0] if ud else None, C_DEF)]
        bx, bw, bh = P, 300, 200
        for k, (tit, v, t, col) in enumerate(cajas):
            x0 = bx + k * (bw + 18)
            RR((x0, by, x0 + bw, by + bh), 22, fill=WHITE)
            d.rectangle(((x0) * s, (by + 22) * s, (x0 + 10) * s, (by + bh - 22) * s), fill=col)
            T(x0 + 26, by + 22, tit, F(800, 24), MUT)
            T(x0 + 26, by + 54, fmt(v) + " m", F(900, 58), INK)
            T(x0 + 26, by + 124, "" if v is None else f"{fmt(v + CERO_MOP)} MOP · {fmt(v + CERO_IGN)} IGN", F(800, 21), col)
            T(x0 + 26, by + 160, "" if t is None else hl(t), F(700, 19), MUT)
        # desnivel (río − defendido a la hora de la última lectura del lado defendido)
        x0 = bx + 2 * (bw + 18); w3 = 1080 - P - x0
        rv = interp(rio, ud[0]) if ud else None; des = None if rv is None else rv - ud[1]
        RR((x0, by, x0 + w3, by + bh), 22, fill=oscuro)
        T(x0 + 24, by + 22, "Desnivel sobre", F(800, 24), WHITE); T(x0 + 24, by + 48, "la defensa", F(800, 24), WHITE)
        T(x0 + 24, by + 80, fmt(des) + " m", F(900, 58), WHITE)
        # variación del desnivel en 24 h
        d24 = None
        if ud and len(dfd) > 1:
            prev = min(dfd, key=lambda x: abs((x[0] - (ud[0] - timedelta(hours=24))).total_seconds()))
            rp = interp(rio, prev[0])
            if rp is not None and prev[0] < ud[0] and abs((prev[0] - ud[0]).total_seconds()) >= 12 * 3600:
                d24 = des - (rp - prev[1]); hrs = (ud[0] - prev[0]).total_seconds() / 3600
        T(x0 + 24, by + 160, "" if d24 is None else f"{'+' if d24 > 0 else '−' if d24 < 0 else '±'}{fmt(abs(d24))} m respecto de hace {hrs:.0f} h", F(800, 18), WHITE)
        return des
    # puerto
    if up:
        T(P, 260, f"Puerto Barranqueras: {fmt(up[1])} m · {hl(up[0])}", F(900, 24), WHITE, "ls")
        T(P, 287, f"= {fmt(up[1] + CERO_MOP)} MOP · {fmt(up[1] + CERO_IGN)} IGN", F(800, 21), WHITE, "ls")
    T(P, 314, "Alturas referidas a la escala del puerto Barranqueras (cero = 41,80 MOP = 41,43 IGN)", F(700, 17), (220, 240, 228), "ls")
    # ---------- gráfico ----------
    y = HH + 26
    T(P, y, f"Últimos {DIAS} días", F(900, 34)); T(1080 - P, y + 8, "izq.: escala del puerto Barranqueras (m) · der.: cotas", F(700, 20), MUT, "ra"); y += 60
    gx0, gx1, gy0, gy1 = P + 50, 1080 - P - 128, y + 10, y + 520
    t0, t1 = D["ini"], D["fin"] + timedelta(hours=6)
    vis = lambda ser: [p for p in ser if t0 - timedelta(hours=12) <= p[0] <= t1]
    vals = [v for _, v in vis(rio) + vis(dfd) + vis(pto)]
    vmin = int((min(vals) - 0.25) * 4) / 4; vmax = int((max(vals) + 0.35) * 4 + 1) / 4
    X = lambda t: gx0 + (t - t0).total_seconds() / (t1 - t0).total_seconds() * (gx1 - gx0)
    Y = lambda v: gy1 - (v - vmin) / (vmax - vmin) * (gy1 - gy0)
    paso = 0.25 if vmax - vmin <= 3 else 0.5
    v = vmin
    while v <= vmax + 1e-9:
        d.line((gx0 * s, Y(v) * s, gx1 * s, Y(v) * s), fill=GRID, width=2 * s)
        T(gx0 - 10, Y(v), fmt(v), F(700, 19), MUT, "rm"); T(gx1 + 10, Y(v), fmt(v + CERO_MOP), F(700, 16), MUT, "lm"); T(gx1 + 72, Y(v), fmt(v + CERO_IGN), F(700, 16), MUT, "lm")
        v += paso
    T(gx1 + 10, gy0 - 26, "MOP", F(800, 16), MUT, "lm"); T(gx1 + 72, gy0 - 26, "IGN", F(800, 16), MUT, "lm")
    dd = t0.replace(hour=0, minute=0) + timedelta(days=1)
    while dd < t1:
        d.line((X(dd) * s, gy0 * s, X(dd) * s, gy1 * s), fill=GRID, width=2 * s)
        T(X(dd + timedelta(hours=12)) if dd + timedelta(hours=12) < t1 else X(dd) + 30, gy1 + 28, f"{DIAC[dd.weekday()]} {dd.day}", F(800, 21), MUT, "ms")
        dd += timedelta(days=1)
    # lluvia diaria: barras celestes desde el pie del gráfico, con escala propia (no es altura)
    LLv = [(t, mm) for t, mm in D.get("lluvia", []) if t0 <= t <= t1]
    if LLv:
        mx = max(30, max(mm for _, mm in LLv)); hb = 170; dpx = (gx1 - gx0) * 86400 / (t1 - t0).total_seconds()
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
        for t, mm in LLv:
            h = mm / mx * hb; bw2 = max(14, dpx * .5) / 2; x = X(t)
            od.rounded_rectangle(((x - bw2) * s, (gy1 - h) * s, (x + bw2) * s, gy1 * s), radius=6 * s, fill=(93, 173, 226, 150))
        img.paste(ov, (0, 0), ov); d = ImageDraw.Draw(img)
        L = lambda pts, c, w: d.line([(x * s, y * s) for x, y in pts], fill=c, width=int(w * s), joint="curve")
        for t, mm in LLv:
            h = mm / mx * hb; T(X(t), gy1 - h - 8, fmt(mm, 1).replace(",0", "") + " mm", F(900, 20), (31, 97, 141), "ms")
    clip = lambda ser: [(X(max(min(t, t1), t0)), Y(v)) for t, v in ser if t0 - timedelta(hours=12) <= t <= t1]
    # franja del desnivel entre los dos lados
    if len(vis(dfd)) > 1:
        pts = [(t, interp(rio, t)) for t, _ in vis(dfd)]
        if all(v is not None for _, v in pts):
            poly = [(X(t), Y(v)) for t, v in pts] + [(X(t), Y(v)) for t, v in reversed(vis(dfd))]
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(ov).polygon([(x * s, yv * s) for x, yv in poly], fill=(41, 128, 205, 34))
            img.paste(ov, (0, 0), ov); d = ImageDraw.Draw(img)
            L = lambda pts, c, w: d.line([(x * s, y * s) for x, y in pts], fill=c, width=int(w * s), joint="curve")
    pp = clip(pto)
    for (xa, ya), (xb, yb) in zip(pp, pp[1:]):                        # puerto: línea gris discontinua
        n = max(1, int(((xb - xa) ** 2 + (yb - ya) ** 2) ** .5 / 16))
        for k in range(0, n, 2):
            L([(xa + (xb - xa) * k / n, ya + (yb - ya) * k / n), (xa + (xb - xa) * (k + 1) / n, ya + (yb - ya) * (k + 1) / n)], C_PTO, 4)
    for ser, col in ((rio, C_RIO), (dfd, C_DEF)):
        q = clip(ser)
        if len(q) > 1: L(q, col, 6)
        for x, yv in q:
            d.ellipse(((x - 8) * s, (yv - 8) * s, (x + 8) * s, (yv + 8) * s), fill=col, outline=WHITE, width=3 * s)
    # rótulos finales
    def rot(ser, col, arriba):
        q = [p for p in ser if t0 <= p[0] <= t1]
        if not q: return
        t, v = q[-1]; x, yv = X(t), Y(v) + (-24 if arriba else 30)
        e = fmt(v) + " m"; fe = F(900, 24); w = tw(e, fe) + 18
        x = min(x, gx1 - w / 2)
        RR((x - w / 2, yv - 17, x + w / 2, yv + 17), 10, fill=col); T(x, yv, e, fe, WHITE, "mm")
    rot(pto, C_PTO, True); rot(rio, C_RIO, True); rot(dfd, C_DEF, False)
    y = gy1 + 52
    # leyenda
    x = P
    for col, nom, dash in ((C_PTO, "Puerto", True), (C_RIO, "Lado río Paraná", False), (C_DEF, "Lado defendido (Urquiza)", False), ((93, 173, 226), "Lluvia diaria (mm)", None)):
        if dash is None:
            RR((x + 8, y + 2, x + 28, y + 22), 4, fill=(93, 173, 226))
        elif dash:
            for k in range(3): d.line(((x + k * 14) * s, (y + 12) * s, (x + k * 14 + 8) * s, (y + 12) * s), fill=col, width=4 * s)
        else:
            d.line((x * s, (y + 12) * s, (x + 36) * s, (y + 12) * s), fill=col, width=6 * s); d.ellipse(((x + 11) * s, (y + 5) * s, (x + 25) * s, (y + 19) * s), fill=col)
        T(x + 40, y + 12, nom, F(800, 18), INK, "lm"); x += 40 + tw(nom, F(800, 18)) + 18
    y += 34
    ov = Image.new("RGBA", (40 * s, 20 * s), (41, 128, 205, 60)); img.paste(ov, (P * s, (y + 3) * s), ov)
    T(P + 50, y + 12, "Franja celeste: desnivel entre el lado del Paraná y el lado defendido", F(700, 19), INK, "lm"); y += 40
    y += 6
    # ---------- valores medidos, en un recuadro del color del nivel del Paraná en Barranqueras ----------
    NA_, RO_, AM_ = (255, 161, 48), (230, 60, 45), (255, 208, 52)
    hp = up[1] if up else None
    nv = 0 if hp is None else 3 if hp >= S.LV_EVAC else 2 if hp >= S.LV_ALERTA else 1 if hp >= S.LV_ALERTA - 0.5 else 0
    colp = {0: GREEN, 1: AM_, 2: NA_, 3: RO_}[nv]; tinta = INK if nv == 1 else WHITE
    nomn = {0: "NORMAL", 1: "VIGILANCIA", 2: "ALERTA", 3: "EVACUACIÓN"}[nv]
    rng = {0: f"por debajo de {fmt(S.LV_ALERTA - 0.5)} m", 1: f"{fmt(S.LV_ALERTA - 0.5)}–{fmt(S.LV_ALERTA)} m",
           2: f"{fmt(S.LV_ALERTA)}–{fmt(S.LV_EVAC)} m", 3: f"supera {fmt(S.LV_EVAC)} m"}[nv]
    y += 8
    RR((P - 24, y, 1080 - P + 24, y + 300), 30, fill=colp)
    T(P, y + 36, f"Río Paraná en Barranqueras: {nomn}", F(900, 28), tinta, "lm")
    T(1080 - P, y + 36, f"nivel {rng}", F(800, 22), tinta, "rm")
    des = valores(y + 74, tuple(int(c * .62) for c in colp))
    y += 326
    T(P, y, "Alturas en m en la escala del puerto Barranqueras (cero 41,80 MOP = 41,43 IGN). Lecturas de escala: Subsecretaría de", F(600, 17), MUT); y += 22
    T(P, y, "Asuntos Hídricos. Puerto: Prefectura Naval / INA. El lado Paraná se interpola a la hora de cada lectura.", F(600, 17), MUT); y += 30

    # ---------- teléfonos y pie (igual que el parte hidrométrico) ----------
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
    TOP = 1686
    d.rounded_rectangle((0, TOP * s, W, (1920 + 60) * s), radius=60 * s, fill=GREY)
    from parte_hidrometrico import logos
    logos(img, A, s, TOP + 8)
    img.resize((1080, 1920), Image.LANCZOS).save(destino)
    return {"rio": ur[1], "rio_t": ur[0].isoformat(), "defendido": ud[1] if ud else None, "defendido_t": ud[0].isoformat() if ud else None,
            "desnivel": None if des is None else round(des, 2), "puerto": up[1] if up else None, "fin_contenido": y}


if __name__ == "__main__":
    destino = Path(sys.argv[1] if len(sys.argv) > 1 else BASE / "docs" / "canal16.png")
    destino.parent.mkdir(parents=True, exist_ok=True)
    r = flyer(datos(), destino)
    r["generado"] = datetime.now(TZ).isoformat(timespec="minutes")
    destino.with_suffix(".json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    print("flyer canal 16:", r)
