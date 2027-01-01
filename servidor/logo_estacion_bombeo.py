"""Logo «Estación de Bombeo · Canal 16» en el mismo esquema que el logo de la Subsecretaría de Asuntos Hídricos:
píldora verde municipal, emblema circular blanco con anillo abierto en dos arcos y dibujo de trazo fino verde y azul
(adentro: el recinto defendido con la ciudad y el canal, el terraplén de la defensa y la bomba axial inclinada que
pasa el agua por encima del terraplén hacia el río Paraná, como la que se ve en la obra), y texto blanco.

  python servidor/logo_estacion_bombeo.py servidor/assets_muni/logo_estacion_bombeo.png
"""
import math, sys
from pathlib import Path

import cairo
from PIL import Image, ImageDraw, ImageFont

AQUI = Path(__file__).resolve().parent
VERDE = (0 / 255, 150 / 255, 64 / 255)
AZUL = (26 / 255, 118 / 255, 210 / 255)
W, H = 2640, 880
CX, CY, RD = 440, 440, 322            # disco blanco del emblema (mismas medidas que el logo de la Subsecretaría)


def emblema(ctx, pildora=True):
    # píldora
    ctx.set_source_rgb(*VERDE)
    if pildora:
        ctx.new_path(); ctx.arc(H / 2, H / 2, H / 2, math.pi / 2, 3 * math.pi / 2); ctx.arc(W - H / 2, H / 2, H / 2, -math.pi / 2, math.pi / 2)
        ctx.close_path(); ctx.fill()
    # anillo abierto en dos arcos (izquierda y derecha) y disco blanco
    ctx.set_source_rgb(1, 1, 1); ctx.set_line_width(15); ctx.set_line_cap(cairo.LINE_CAP_BUTT)
    g = math.radians(28)
    ctx.new_path(); ctx.arc(CX, CY, 366, math.pi / 2 + g, 3 * math.pi / 2 - g); ctx.stroke()
    ctx.new_path(); ctx.arc(CX, CY, 366, -math.pi / 2 + g, math.pi / 2 - g); ctx.stroke()
    ctx.new_path(); ctx.arc(CX, CY, RD, 0, 2 * math.pi); ctx.fill()
    # dibujo interior, recortado al disco
    ctx.save(); ctx.new_path(); ctx.arc(CX, CY, RD - 4, 0, 2 * math.pi); ctx.clip()
    ctx.translate(CX + 44, CY + 36); ctx.scale(0.94, 0.94)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND); ctx.set_line_cap(cairo.LINE_CAP_ROUND)

    def linea(pts, col=VERDE, w=13, cerrar=False, relleno=None):
        ctx.new_path(); ctx.move_to(*pts[0])
        for p in pts[1:]: ctx.line_to(*p)
        if cerrar: ctx.close_path()
        if relleno:
            ctx.set_source_rgb(*relleno); ctx.fill_preserve()
        ctx.set_source_rgb(*col); ctx.set_line_width(w); ctx.stroke()

    def ola(x0, x1, y, amp=9, per=62, col=AZUL, w=11):
        ctx.new_path(); n = int((x1 - x0) / 4)
        for k in range(n + 1):
            x = x0 + (x1 - x0) * k / n; yy = y + amp * math.sin((x - x0) / per * 2 * math.pi)
            (ctx.move_to if k == 0 else ctx.line_to)(x, yy)
        ctx.set_source_rgb(*col); ctx.set_line_width(w); ctx.stroke()

    # ciudad del lado defendido (silueta de trazo, como en el logo de la Subsecretaría)
    linea([(-330, 30), (-290, 30), (-290, -70), (-235, -70), (-235, -20), (-200, -20), (-200, -118), (-140, -118),
           (-140, -40), (-112, -40), (-112, 30)], w=12)
    for x, y0, y1 in ((-262, -48, -22), (-170, -96, -70), (-170, -52, -30)):
        linea([(x, y0), (x, y1)], w=9)
    # terreno y canal del lado defendido (agua más baja)
    linea([(-340, 30), (-112, 30)], w=12)
    linea([(-318, 30), (-282, 196), (-160, 196), (-126, 128)], w=12)         # sección del canal
    ola(-300, -150, 96); ola(-290, -160, 134, amp=7); ola(-280, -172, 170, amp=6)
    # terraplén de la defensa (trapecio) y río Paraná del otro lado (agua más alta)
    linea([(-126, 128), (-20, -6), (92, -6), (210, 150), (340, 150)], w=13)
    ola(150, 330, 56); ola(178, 330, 96, amp=7); ola(205, 330, 132, amp=6)
    # bomba axial inclinada: columna desde el canal, por encima del terraplén
    ang = math.atan2(-178, 240)                                                 # de (-205,130) a (35,-48)
    ux, uy = math.cos(ang), math.sin(ang); px, py = -uy, ux; r = 24
    a, b = (-238, 176), (30, -44)
    linea([(a[0] + px * r, a[1] + py * r), (b[0] + px * r, b[1] + py * r), (b[0] - px * r, b[1] - py * r), (a[0] - px * r, a[1] - py * r)],
          w=11, cerrar=True, relleno=(1, 1, 1))
    for t in (0.33, 0.66):                                                      # juntas de la columna
        cx_, cy_ = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        linea([(cx_ + px * r, cy_ + py * r), (cx_ - px * r, cy_ - py * r)], w=8)
    # cabezal, motor y descarga hacia el río
    linea([(14, -92), (70, -92), (70, -30), (14, -30)], w=11, cerrar=True, relleno=(1, 1, 1))           # cabezal
    linea([(18, -160), (66, -160), (66, -100), (18, -100)], w=11, cerrar=True, relleno=AZUL)           # motor
    linea([(42, -160), (42, -178)], w=10)
    linea([(70, -76), (150, -76), (176, -50), (176, 8)], w=12)                  # caño de descarga (borde superior)
    linea([(70, -46), (138, -46), (148, -36), (148, 8)], w=12)                  # (borde inferior)
    # chorro que cae al río
    for dx in (150, 162, 174):
        linea([(dx, 24), (dx, 40)], col=AZUL, w=8)
    ctx.restore()


def logo(destino, lineas=("ESTACIÓN DE BOMBEO", "CANAL 16", "Defensa Av. Arribálzaga")):
    sup = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H); ctx = cairo.Context(sup)
    ctx.set_antialias(cairo.ANTIALIAS_BEST); emblema(ctx)
    sup.write_to_png(str(destino))
    # textos (Montserrat, blanco) con Pillow
    img = Image.open(destino).convert("RGBA"); d = ImageDraw.Draw(img)
    def M(w, z):
        f = ImageFont.truetype(str(AQUI / "assets_muni" / "fonts" / "Montserrat-VF.ttf"), z); f.set_variation_by_axes([w]); return f
    x = 900
    d.text((x, 262), lineas[0], font=M(700, 104), fill="white", anchor="ls")
    d.text((x, 470), lineas[1], font=M(800, 196), fill="white", anchor="ls")
    d.text((x, 600), lineas[2], font=M(500, 92), fill="white", anchor="ls")
    d.text((x, 712), "Municipalidad de Resistencia", font=M(500, 70), fill=(220, 240, 228), anchor="ls")
    img.save(destino)


def solo_emblema(destino):
    """Emblema solo (anillo blanco y disco con el dibujo), fondo transparente, 880×880: para encabezados verdes."""
    sup = cairo.ImageSurface(cairo.FORMAT_ARGB32, H, H); ctx = cairo.Context(sup); ctx.set_antialias(cairo.ANTIALIAS_BEST)
    emblema(ctx, pildora=False); sup.write_to_png(str(destino))


if __name__ == "__main__":
    dst = Path(sys.argv[1] if len(sys.argv) > 1 else AQUI / "assets_muni" / "logo_estacion_bombeo.png")
    logo(dst); solo_emblema(dst.with_name("emblema_estacion_bombeo.png")); print("logo →", dst)
