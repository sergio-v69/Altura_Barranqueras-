"""Arma la app del celular (carpeta docs/) a partir de la plantilla y del motor del simulador de escritorio."""
import json, re, sys
from pathlib import Path
from PIL import Image, ImageDraw

AQUI = Path(__file__).resolve().parent
AB = AQUI.parents[1]
SIM = (AB / "servidor" / "index.html").read_text(encoding="utf-8")
lineas = SIM.split("\n")
pick = lambda pref: next(l for l in lineas if l.startswith(pref))

Dfull = json.loads(pick("let D = ")[len("let D = "):].rstrip(";"))
const = "\n".join([
    pick("const P = ").replace(", L = D.lags;", ";"),
    pick("const BP05="), pick("const cf="), pick("function hq("), pick("const LV = "), pick("const MCP = "), pick("const M5 = "),
    "const PAR = " + json.dumps(Dfull["par"]) + ";",
    "const L = " + json.dumps(Dfull["lags"]) + ";",
    "const QTMAX = " + str(round(Dfull["qtmax"])) + ";",
])
i = SIM.index("// ---------- rango de datos previos"); j = SIM.index("const S=expand(")
motor = SIM[i:j].strip()
yp = SIM[SIM.index("const SY="):SIM.index("const YQ=")].strip()

def construir(salida, data_json):
    salida = Path(salida); salida.mkdir(parents=True, exist_ok=True)
    data = Path(data_json).read_text(encoding="utf-8")
    html = (AQUI / "app_plantilla.html").read_text(encoding="utf-8")
    html = html.replace("/*@@CONST@@*/", const).replace("/*@@MOTOR@@*/", motor).replace("/*@@DATA0@@*/", data).replace("/*@@YP@@*/", yp)
    assert "@@" not in html
    (salida / "index.html").write_text(html, encoding="utf-8")
    (salida / "manifest.webmanifest").write_text(json.dumps({
        "name": "Altura Puerto Barranqueras", "short_name": "Barranqueras",
        "description": "Altura del Paraná en Barranqueras: pronóstico y simulador de caudales",
        "lang": "es-AR", "start_url": "./", "scope": "./", "display": "standalone",
        "background_color": "#f2f4f1", "theme_color": "#16507a",
        "icons": [{"src": "icono-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "icono-512.png", "sizes": "512x512", "type": "image/png"},
                  {"src": "icono-512-maskable.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}]},
        ensure_ascii=False, indent=1), encoding="utf-8")
    (salida / "sw.js").write_text((AQUI / "sw.js").read_text(encoding="utf-8"), encoding="utf-8")
    for n, pad in [(192, .1), (180, .1), (512, .1)]:
        icono(n, pad).save(salida / f"icono-{n}.png")
    icono(512, .22).save(salida / "icono-512-maskable.png")
    (salida / ".nojekyll").write_text("")
    if not (salida / "data.json").exists() or Path(data_json).resolve() != (salida / "data.json").resolve():
        (salida / "data.json").write_text(data, encoding="utf-8")
    print("app en", salida)

def icono(n, pad):
    """Ícono: limnímetro (escala) con el nivel del río y una ola."""
    s = 4 * n; im = Image.new("RGB", (s, s), "#16507a"); d = ImageDraw.Draw(im)
    p = int(s * pad); w = s - 2 * p
    agua = p + int(w * .58)
    d.rectangle([p - s, agua, s * 2, s * 2], fill="#2a78d6")
    import math
    pts = [(x, agua - int(w * .045 * math.sin(2 * math.pi * (x - p) / (w * .5)))) for x in range(0, s + 1, 8)]
    d.polygon(pts + [(s, s), (0, s)], fill="#2a78d6")
    ex = p + int(w * .40); ew = int(w * .2)
    d.rectangle([ex, p + int(w * .08), ex + ew, p + int(w * .92)], fill="#ffffff")
    for k in range(9):
        y = p + int(w * (.14 + k * .09)); L = ew if k % 2 == 0 else ew // 2
        d.rectangle([ex + ew - L, y, ex + ew, y + max(4, int(w * .022))], fill="#16507a")
    d.rectangle([ex - int(w * .12), agua - int(w * .016), ex + ew + int(w * .12), agua + int(w * .016)], fill="#eb6834")
    return im.resize((n, n), Image.LANCZOS)

if __name__ == "__main__":
    construir(sys.argv[1], sys.argv[2])
