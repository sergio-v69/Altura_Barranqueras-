"""Pronóstico Hidrométrico del río Paraná tramo argentino (INA, ina.gov.ar/archivos/alerta/TabProno<AAAAMMDD>.pdf).
La tabla del PDF es una imagen: se rasteriza con pdftoppm, se ubica la grilla por sus líneas y se lee celda por celda
con tesseract. Cada fila se valida (niveles de alerta y evacuación conocidos, mínimo ≤ central ≤ máximo); si algo no
cierra, esa fila no se usa. Necesita poppler-utils y tesseract-ocr (los instala el workflow de GitHub)."""
import re, subprocess, tempfile
from datetime import date, timedelta
from pathlib import Path
import numpy as np

URL = "https://www.ina.gov.ar/archivos/alerta/TabProno{f}.pdf"
MESES = {m: i for i, m in enumerate(["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"], 1)}
# niveles publicados en la misma tabla: sirven para comprobar que el OCR leyó la fila correcta
CONTROL = {"BARRANQUERAS": (6.00, 6.50), "CORRIENTES": (6.50, 7.00), "GOYA": (5.20, 5.70), "RECONQUISTA": (5.10, 5.30),
           "LA PAZ": (5.80, 6.15), "PARANA": (4.70, 5.00), "SANTA FE": (5.30, 5.70), "ROSARIO": (5.00, 5.30)}
COL_BASE = {"BARRANQUERAS": "H_Barranqueras", "CORRIENTES": "H_Corrientes"}


def _grupos(idx):
    g = []
    for i in idx:
        if g and i - g[-1][-1] <= 2: g[-1].append(i)
        else: g.append([i])
    return [(x[0] + x[-1]) // 2 for x in g]


def _num(t):
    t = t.strip().replace(",", ".")
    if re.fullmatch(r"\d\.\d{2}", t): return float(t)
    if re.fullmatch(r"\d{3}", t): return int(t) / 100          # «470» = 4.70 (el OCR perdió el punto)
    if re.fullmatch(r"1\d\.\d{2}", t): return float(t)
    return None


def _fecha(t):
    m = re.search(r"(\d{1,2})\s*-\s*([a-z]{3})\s*-\s*(20\d\d)", t.lower())
    return date(int(m.group(3)), MESES[m.group(2)], int(m.group(1))).isoformat() if m and m.group(2) in MESES else None


def leer_pdf(pdf):
    """Devuelve {'fechas': {'hoy','p1','p2'}, 'filas': {ESTACION: {...}}, 'descartadas': [...]}."""
    from PIL import Image
    tmp = Path(tempfile.mkdtemp())
    subprocess.run(["pdftoppm", "-r", "300", "-png", "-f", "1", "-l", "1", str(pdf), str(tmp / "p")], check=True, capture_output=True)
    im = Image.open(next(tmp.glob("p*.png"))).convert("L"); a = np.array(im) < 140; H, W = a.shape
    hl = _grupos(np.where(a.sum(1) > 0.5 * W)[0])
    if len(hl) < 8: raise RuntimeError(f"no encuentro la grilla de la tabla ({len(hl)} líneas horizontales)")
    def ocr(x0, y0, x1, y1, wl=None, psm="7"):
        c = im.crop((x0 + 4, y0 + 4, x1 - 4, y1 - 4)); esc = 2 if psm == "7" else 3
        c = c.resize((c.width * esc, c.height * esc)); f = tmp / "c.png"; c.save(f)
        cmd = ["tesseract", str(f), "-", "--psm", psm] + (["-c", "tessedit_char_whitelist=" + wl] if wl else [])
        return subprocess.run(cmd, capture_output=True, text=True).stdout.strip()
    # filas de datos: las que empiezan con un nombre de estación conocido
    vd = None; filas, desc, fechas = {}, [], {}
    for r in range(len(hl) - 1):
        ya, yb = hl[r], hl[r + 1]
        if not 25 < yb - ya < 90: continue
        if vd is None:                                        # columnas: líneas verticales que cruzan las filas de datos
            y_ini = ya; y_fin = hl[min(r + 8, len(hl) - 1)]
            vd = _grupos(np.where(a[y_ini + 3:y_fin - 3].sum(0) > 0.85 * (y_fin - y_ini - 6))[0])
            if len(vd) < 14: vd = None; continue
        nombre = re.sub(r"[^A-ZÁÉÍÓÚ ]", "", ocr(vd[0], ya, vd[1], yb).upper()).strip()
        nombre = nombre.replace("Á", "A").replace("É", "E").replace("Í", "I").replace("Ó", "O").replace("Ú", "U")
        if nombre not in CONTROL:
            if "/" not in nombre and not fechas and r > 0:
                f0 = _fecha(ocr(vd[1], ya, vd[2], yb))
                if f0:                                        # fila de fechas del encabezado
                    fechas = {"hoy": f0, "p1": _fecha(ocr(vd[6], ya, vd[9], yb)), "p2": _fecha(ocr(vd[10], ya, vd[13], yb))}
            continue
        v = []
        for k in (1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12):
            x = _num(ocr(vd[k], ya, vd[k + 1], yb, "0123456789."))
            for alt in ("8", "13", "6"):              # si una celda no se lee, otro modo de tesseract
                if x is not None: break
                x = _num(ocr(vd[k], ya, vd[k + 1], yb, "0123456789.", psm=alt))
            v.append(x)
        hoy, media, bajas, alerta, evac, mi1, ce1, ma1, mi2, ce2, ma2 = v
        al_ok, ev_ok = CONTROL[nombre]
        ok = (None not in v and abs(alerta - al_ok) < 0.011 and abs(evac - ev_ok) < 0.011
              and mi1 <= ce1 <= ma1 and mi2 <= ce2 <= ma2 and all(0 < x < 12 for x in (hoy, mi1, ma1, mi2, ma2)))
        if ok:
            filas[nombre] = {"hoy": hoy, "p1": (mi1, ce1, ma1), "p2": (mi2, ce2, ma2)}
        else:
            desc.append({nombre: v})
    if not fechas.get("hoy") or not fechas.get("p1") or not fechas.get("p2"):
        raise RuntimeError(f"no pude leer las fechas del encabezado ({fechas})")
    return {"fechas": fechas, "filas": filas, "descartadas": desc}


def buscar_y_leer(bajar, carpeta, hoy=None, pagina=None):
    """Busca el TabProno más nuevo (enlace en la página del alerta o, si no, por fecha hacia atrás), lo guarda y lo lee."""
    hoy = hoy or date.today(); carpeta.mkdir(parents=True, exist_ok=True)
    cands = []
    if pagina:
        cands += [m for m in re.findall(r"TabProno(\d{8})\.pdf", pagina)]
    cands += [(hoy - timedelta(days=i)).strftime("%Y%m%d") for i in range(8)]
    vistos = set()
    for f in sorted(set(cands), reverse=True):
        if f in vistos: continue
        vistos.add(f); destino = carpeta / f"TabProno{f}.pdf"
        if not destino.exists():
            try:
                pdf = bajar(URL.format(f=f), timeout=60, intentos=1)
            except Exception:
                continue
            if not pdf.startswith(b"%PDF"): continue
            destino.write_bytes(pdf)
        return f, destino, leer_pdf(destino)
    raise RuntimeError("no encontré ningún TabProno de los últimos 8 días")
