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
    ctx.translate(CX + 58, CY + 24); ctx.scale(0.86, 0.86)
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

    CEL = (133 / 255, 203 / 255, 240 / 255); ROJO = (214 / 255, 40 / 255, 40 / 255); ROJO_O = (150 / 255, 22 / 255, 22 / 255)
    # agua celeste: canal del lado defendido (más baja) y río Paraná (más alta)
    linea([(-242, 88), (-226, 196), (-160, 196), (-126, 128), (-94, 88)], col=CEL, w=1, cerrar=True, relleno=CEL)
    linea([(131, 46), (210, 150), (380, 150), (380, 46)], col=CEL, w=1, cerrar=True, relleno=CEL)
    # casa simple a un costado del canal
    linea([(-372, 30), (-372, -42), (-320, -96), (-268, -42), (-268, 30)], w=12)
    linea([(-332, 30), (-332, -10), (-308, -10), (-308, 30)], w=10)
    # terreno y canal del lado defendido
    linea([(-400, 30), (-250, 30)], w=12)
    linea([(-250, 30), (-226, 196), (-160, 196), (-126, 128)], w=12)
    ola(-236, -108, 96); ola(-228, -130, 134, amp=7); ola(-220, -150, 170, amp=6)
    # terraplén de la defensa y río Paraná del otro lado
    linea([(-126, 128), (-20, -6), (92, -6), (210, 150), (380, 150)], w=13)
    ola(150, 340, 56); ola(178, 340, 96, amp=7); ola(205, 340, 132, amp=6)
    # bomba axial inclinada (roja): columna desde el canal, por encima del terraplén
    ang = math.atan2(-44 - 178, 30 + 196)
    ux, uy = math.cos(ang), math.sin(ang); px, py = -uy, ux; r = 19
    a, b = (-196, 178), (30, -44)
    linea([(a[0] + px * r, a[1] + py * r), (b[0] + px * r, b[1] + py * r), (b[0] - px * r, b[1] - py * r), (a[0] - px * r, a[1] - py * r)],
          col=ROJO_O, w=9, cerrar=True, relleno=ROJO)
    for t in (0.33, 0.66):                                                      # juntas de la columna
        cx_, cy_ = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        linea([(cx_ + px * (r - 6), cy_ + py * (r - 6)), (cx_ - px * (r - 6), cy_ - py * (r - 6))], col=(1, 1, 1), w=7)
    # cabezal, motor y descarga hacia el río (rojos)
    linea([(14, -92), (70, -92), (70, -30), (14, -30)], col=ROJO_O, w=9, cerrar=True, relleno=ROJO)
    linea([(18, -160), (66, -160), (66, -100), (18, -100)], col=ROJO_O, w=9, cerrar=True, relleno=ROJO_O)
    linea([(42, -160), (42, -178)], col=ROJO_O, w=10)
    linea([(70, -76), (150, -76), (176, -50), (176, 8), (148, 8), (148, -36), (138, -46), (70, -46)], col=ROJO_O, w=9, cerrar=True, relleno=ROJO)
    for dx in (150, 162, 174):                                                  # chorro que cae al río
        linea([(dx, 22), (dx, 38)], col=AZUL, w=8)
    ctx.restore()


def logo(destino, lineas=("ESTACIÓN DE BOMBEO", "CANAL 16", "Defensa Av. Lynch Arribálzaga")):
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
