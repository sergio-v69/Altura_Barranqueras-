"""Excel con la evolución día por día de los pronósticos de altura en Puerto Barranqueras.

Lo genera el servidor al final de cada actualización (servidor_barranqueras.py --actualizar) a partir de la base
datos/barranqueras.db: tabla pronosticos_emitidos (M5 y machine learning), tabla pronostico_ina (INA oficial)
y la serie observada. Necesita openpyxl (py -m pip install openpyxl).
"""
from datetime import date, datetime, timedelta

from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

FUENTE = "Arial"
F = lambda **k: Font(name=FUENTE, **k)
AZUL = PatternFill("solid", fgColor="16507A")
GRIS = PatternFill("solid", fgColor="F2F2F2")
ESC = PatternFill("solid", fgColor="EDEDED")
LINEA = Border(bottom=Side(style="thin", color="BFBFBF"))
FMT_H, FMT_F = "0.00", "dd/mm/yyyy"
DIAS_SEM = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
METODOS = ["M5 El Niño", "M5 general", "ML", "INA", "Persistencia"]
NOM = {"M5 El Niño": "M5 (calibración El Niño)", "M5 general": "M5 (calibración general)", "ML": "Machine learning",
       "INA": "INA oficial", "Persistencia": "Persistencia (altura del día de emisión)"}
HZ = 14
N_EMI = 30        # emisiones que se muestran en las hojas de evolución
D_OBS = 400       # días de altura observada que se copian


def _d(s):
    return date.fromisoformat(s)


def _cab(ws, fila, textos, anchos=None):
    for j, t in enumerate(textos, 1):
        c = ws.cell(fila, j, t)
        c.font = F(bold=True, color="FFFFFF"); c.fill = AZUL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    if anchos:
        for j, a in enumerate(anchos, 1):
            ws.column_dimensions[get_column_letter(j)].width = a


def _leer(c):
    obs = c.execute("SELECT fecha, H_Barranqueras FROM serie WHERE H_Barranqueras IS NOT NULL ORDER BY fecha DESC LIMIT ?",
                    (D_OBS,)).fetchall()
    obs = sorted((r[0], r[1]) for r in obs)
    pr = c.execute("SELECT emision, metodo, fecha, horizonte, medio, inferior, superior, origen FROM pronosticos_emitidos "
                   "ORDER BY emision, metodo, fecha").fetchall()
    ina = c.execute("SELECT emision, fecha, medio, inferior, superior FROM pronostico_ina WHERE estacion='Barranqueras' "
                    "ORDER BY emision, fecha").fetchall()
    filas = [tuple(r) for r in pr]
    for e, f, m, lo, hi in ina:
        h = (_d(f) - _d(e)).days
        if 1 <= h <= HZ and m is not None:
            filas.append((e, "INA", f, h, m, lo, hi, "emitido"))
    # persistencia: la altura del día de emisión repetida (referencia para medir si un método aporta)
    hobs = dict(obs)
    for e in sorted({r[0] for r in filas}):
        if e in hobs:
            for h in range(1, HZ + 1):
                filas.append((e, "Persistencia", (_d(e) + timedelta(days=h)).isoformat(), h, hobs[e], None, None, "referencia"))
    filas.sort(key=lambda r: (r[0], METODOS.index(r[1]) if r[1] in METODOS else 9, r[2]))
    return obs, filas


def generar(c, destino, alerta_txt="", niveles=(6.0, 6.5, 1.93)):
    """c: conexión sqlite (row_factory cualquiera). Devuelve un texto corto con lo que se escribió."""
    obs, filas = _leer(c)
    if not obs:
        raise RuntimeError("la base no tiene alturas observadas")
    t_ult, h_ult = obs[-1]
    emis = sorted({r[0] for r in filas})
    ult = emis[-1] if emis else None
    alerta, evac, bajas = niveles
    wb = Workbook()
    wb.calculation.fullCalcOnLoad = True

    # ---------------------------------------------------------------- Observado
    wo = wb.active; wo.title = "Observado"
    _cab(wo, 1, ["Fecha", "Altura observada (m)"], [13, 14])
    for i, (f, h) in enumerate(obs, 2):
        wo.cell(i, 1, _d(f)).number_format = FMT_F
        wo.cell(i, 2, h).number_format = FMT_H
    wo.freeze_panes = "A2"
    n_obs = len(obs) + 1
    OBS_F, OBS_H = f"Observado!$A$2:$A${n_obs}", f"Observado!$B$2:$B${n_obs}"
    obs_de = lambda ref: f'=IFERROR(INDEX({OBS_H},MATCH({ref},{OBS_F},0)),"")'

    # ---------------------------------------------------------------- Historial (tabla larga)
    wh = wb.create_sheet("Historial")
    _cab(wh, 1, ["Emisión", "Método", "Origen", "Fecha pronosticada", "Horizonte (días)", "Pronóstico (m)",
                 "Banda inferior (m)", "Banda superior (m)", "Observado (m)", "Error (m)", "Error² (m²)"],
         [12, 15, 13, 13, 10, 12, 12, 12, 12, 10, 11])
    filas_h = sorted(filas, key=lambda r: (r[0], METODOS.index(r[1]) if r[1] in METODOS else 9, r[2]), reverse=True)
    for i, (e, met, f, h, m, lo, hi, org) in enumerate(filas_h, 2):
        wh.cell(i, 1, _d(e)).number_format = FMT_F
        wh.cell(i, 2, met); wh.cell(i, 3, org)
        wh.cell(i, 4, _d(f)).number_format = FMT_F
        wh.cell(i, 5, h)
        for j, v in ((6, m), (7, lo), (8, hi)):
            if v is not None:
                wh.cell(i, j, round(v, 3)).number_format = FMT_H
        wh.cell(i, 9, obs_de(f"D{i}")).number_format = FMT_H
        wh.cell(i, 10, f'=IF(OR(I{i}="",F{i}=""),"",F{i}-I{i})').number_format = "+0.00;-0.00;0.00"
        wh.cell(i, 11, f'=IF(J{i}="","",J{i}^2)').number_format = "0.000"
    n_h = len(filas_h) + 1
    wh.freeze_panes = "A2"; wh.auto_filter.ref = f"A1:K{n_h}"
    wh["J1"].comment = Comment("Pronóstico − observado. Positivo: el método sobreestimó la altura.", "servidor")

    # ---------------------------------------------------------------- Evolución por método (matriz)
    def matriz(nombre, metodo):
        ws = wb.create_sheet(nombre)
        sub = [r for r in filas if r[1] == metodo]
        es = sorted({r[0] for r in sub})[-N_EMI:]
        sub = [r for r in sub if r[0] in es]
        ws["A1"] = f"{NOM[metodo]}: altura pronosticada para cada fecha (filas) según el día de emisión (columnas)"
        ws["A1"].font = F(bold=True, size=12)
        ws["A2"] = ("Cada columna es un pronóstico emitido con los datos de ese día; leyendo una fila de izquierda a derecha "
                    "se ve cómo fue cambiando el pronóstico para esa fecha a medida que se acercaba. Gris: más de 6 días de "
                    "anticipación (escenario).")
        ws["A2"].font = F(italic=True, size=9, color="595959")
        if not sub:
            ws["A4"] = "Todavía no hay pronósticos guardados de este método."; ws["A4"].font = F()
            return
        fechas = sorted({r[2] for r in sub})
        _cab(ws, 4, ["Fecha", "Observado (m)"] + [_d(e).strftime("%d/%m") for e in es], [12, 11] + [7.2] * len(es))
        ws.cell(4, 1).value = "Fecha pronosticada"
        for j, e in enumerate(es, 3):
            ws.cell(3, j, _d(e)).number_format = "dd/mm/yy"
            ws.cell(3, j).font = F(size=8, color="7F7F7F"); ws.cell(3, j).alignment = Alignment(horizontal="center")
        ws.cell(3, 2, "emisión →").font = F(size=8, color="7F7F7F")
        val = {(r[0], r[2]): r for r in sub}
        for i, f in enumerate(fechas, 5):
            ws.cell(i, 1, _d(f)).number_format = "ddd dd/mm/yy"
            ws.cell(i, 2, obs_de(f"A{i}")).number_format = FMT_H
            ws.cell(i, 2).font = F(bold=True)
            for j, e in enumerate(es, 3):
                r = val.get((e, f))
                if r:
                    c_ = ws.cell(i, j, round(r[4], 2)); c_.number_format = FMT_H; c_.font = F(size=9)
                    if r[3] > 6:
                        c_.fill = ESC
                    if r[7] == "reconstruido":
                        c_.font = F(size=9, italic=True)
        ult_f, ult_c = 4 + len(fechas), get_column_letter(2 + len(es))
        rng = f"C5:{ult_c}{ult_f}"
        ws.conditional_formatting.add(rng, CellIsRule(operator="greaterThanOrEqual", formula=[str(evac)],
                                                      font=Font(name=FUENTE, bold=True, color="C00000"),
                                                      fill=PatternFill("solid", fgColor="F8CBAD")))
        ws.conditional_formatting.add(rng, CellIsRule(operator="between", formula=[str(alerta), str(evac - 0.0001)],
                                                      font=Font(name=FUENTE, bold=True, color="9C5700"),
                                                      fill=PatternFill("solid", fgColor="FFE699")))
        ws.conditional_formatting.add(f"B5:B{ult_f}", ColorScaleRule(start_type="min", start_color="DDEBF7",
                                                                    end_type="max", end_color="5B9BD5"))
        ws.freeze_panes = "C5"
        ws.cell(ult_f + 2, 1, "Cursiva: pronóstico reconstruido (calculado después, solo con los datos que había ese día). "
                              "Amarillo: alerta (≥ 6,00 m). Rojo: evacuación (≥ 6,50 m).").font = F(size=9, italic=True)

    matriz("Evolución M5 El Niño", "M5 El Niño")
    matriz("Evolución M5 general", "M5 general")
    matriz("Evolución ML", "ML")
    matriz("Evolución INA", "INA")

    # ---------------------------------------------------------------- Errores por horizonte (fórmulas sobre Historial)
    we = wb.create_sheet("Errores")
    we["A1"] = "Error de cada método según la anticipación (solo días que ya tienen altura observada)"
    we["A1"].font = F(bold=True, size=12)
    we["A2"] = ("Sesgo = promedio de (pronóstico − observado); RMSE = raíz del error cuadrático medio; N = cantidad de "
                "pronósticos evaluados. Se recalcula solo con cada actualización, a medida que llegan las alturas observadas.")
    we["A2"].font = F(italic=True, size=9, color="595959")
    we.cell(4, 1, "Horizonte (días)")
    for k, met in enumerate(METODOS):
        c0 = 2 + 3 * k
        we.merge_cells(start_row=4, start_column=c0, end_row=4, end_column=c0 + 2)
        we.cell(4, c0, met)
        for j, t in enumerate(["N", "Sesgo (m)", "RMSE (m)"]):
            we.cell(5, c0 + j, t)
    for fila in (4, 5):
        for j in range(1, 2 + 3 * len(METODOS)):
            cc = we.cell(fila, j); cc.font = F(bold=True, color="FFFFFF"); cc.fill = AZUL
            cc.alignment = Alignment(horizontal="center", wrap_text=True)
    we.column_dimensions["A"].width = 11
    B, E, K, J = (f"Historial!${x}$2:${x}${n_h}" for x in "BEKJ")
    for h in range(1, HZ + 1):
        i = 5 + h
        we.cell(i, 1, h).font = F(bold=True)
        for k, met in enumerate(METODOS):
            c0 = 2 + 3 * k
            m_ref = f'"{met}"'
            n = f"COUNTIFS({B},{m_ref},{E},$A{i},{K},\">=0\")"
            we.cell(i, c0, f"={n}")
            we.cell(i, c0 + 1, f'=IFERROR(SUMIFS({J},{B},{m_ref},{E},$A{i})/{n},"")').number_format = "+0.00;-0.00;0.00"
            we.cell(i, c0 + 2, f'=IFERROR(SQRT(SUMIFS({K},{B},{m_ref},{E},$A{i})/{n}),"")').number_format = "0.00"
            for j in range(3):
                we.column_dimensions[get_column_letter(c0 + j)].width = 9
                we.cell(i, c0 + j).font = F()
                if h > 6:
                    we.cell(i, c0 + j).fill = ESC
    we.freeze_panes = "B6"
    we.cell(6 + HZ + 1, 1, "Gris: más de 6 días (escenario). La persistencia repite la altura del día de emisión: un método "
                           "sirve en un horizonte si su RMSE es menor que el de la persistencia.").font = F(size=9, italic=True)

    # ---------------------------------------------------------------- Resumen (primera hoja)
    wr = wb.create_sheet("Resumen", 0)
    wr["A1"] = "Pronóstico de altura del río Paraná — Puerto Barranqueras"
    wr["A1"].font = F(bold=True, size=14, color="16507A")
    wr["A2"] = (f"Generado el {datetime.now():%d/%m/%Y %H:%M} · última altura observada {h_ult:.2f} m del "
                f"{_d(t_ult):%d/%m/%Y}".replace(".", ",", 1))
    wr["A2"].font = F(size=10)
    if alerta_txt:
        wr["A3"] = alerta_txt
        wr["A3"].font = F(bold=True, size=10, color="C00000" if alerta_txt.startswith("***") else "375623")
    # niveles de referencia (los usa la columna Estado)
    wr["N5"], wr["O5"] = "Nivel de referencia", "Altura (m)"
    for cc in (wr["N5"], wr["O5"]):
        cc.font = F(bold=True, color="FFFFFF"); cc.fill = AZUL
    for i, (t, v) in enumerate((("Evacuación", evac), ("Alerta", alerta), ("Aguas bajas", bajas)), 6):
        wr.cell(i, 14, t).font = F(); x = wr.cell(i, 15, v); x.number_format = FMT_H; x.font = F(color="0000FF")
    wr["N9"] = "Niveles del protocolo local (PNA / Defensa Civil). Se pueden cambiar acá."
    wr["N9"].font = F(size=8, italic=True, color="7F7F7F")
    wr.column_dimensions["N"].width = 18; wr.column_dimensions["O"].width = 10

    cab = ["Fecha", "Día", "Anticipación (días)", "M5 El Niño (m)", "Banda P5 (m)", "Banda P95 (m)", "M5 general (m)",
           "Machine learning (m)", "INA oficial (m)", "INA mín. (m)", "INA máx. (m)", "Estado según M5 El Niño"]
    _cab(wr, 5, cab, [11, 6, 11, 11, 10, 10, 11, 12, 10, 9, 9, 20])
    wr.row_dimensions[5].height = 30
    ult_de = {}
    for met in ("M5 El Niño", "M5 general", "ML", "INA"):
        es = sorted({r[0] for r in filas if r[1] == met})
        if es:
            ult_de[met] = (es[-1], {r[2]: r for r in filas if r[1] == met and r[0] == es[-1]})
    base_f = _d(ult) if ult else _d(t_ult)
    for k in range(1, HZ + 1):
        i, f = 5 + k, (base_f + timedelta(days=k)).isoformat()
        wr.cell(i, 1, _d(f)).number_format = FMT_F
        wr.cell(i, 2, DIAS_SEM[_d(f).weekday()]); wr.cell(i, 3, k)

        def put(col, met, idx):
            if met in ult_de and f in ult_de[met][1]:
                v = ult_de[met][1][f][idx]
                if v is not None:
                    wr.cell(i, col, round(v, 2)).number_format = FMT_H
        put(4, "M5 El Niño", 4); put(5, "M5 El Niño", 5); put(6, "M5 El Niño", 6)
        put(7, "M5 general", 4); put(8, "ML", 4)
        put(9, "INA", 4); put(10, "INA", 5); put(11, "INA", 6)
        wr.cell(i, 12, f'=IF(D{i}="","",IF(D{i}>=$O$6,"Evacuación",IF(D{i}>=$O$7,"Alerta",'
                       f'IF(D{i}>=$O$7-0.5,"Cerca de alerta",IF(D{i}<=$O$8,"Aguas bajas","Normal")))))')
        for j in range(1, 13):
            cc = wr.cell(i, j); cc.font = F(bold=(j == 4)); cc.border = LINEA
            if k > 6:
                cc.fill = ESC
    fin = 5 + HZ
    wr.conditional_formatting.add(f"L6:L{fin}", FormulaRule(formula=[f'$L6="Evacuación"'],
                                                           font=Font(name=FUENTE, bold=True, color="C00000")))
    wr.conditional_formatting.add(f"L6:L{fin}", FormulaRule(formula=[f'$L6="Alerta"'],
                                                           font=Font(name=FUENTE, bold=True, color="9C5700")))
    emis_txt = " · ".join(f"{NOM[m]}: emitido {_d(v[0]):%d/%m}" for m, v in ult_de.items())
    wr.cell(fin + 1, 1, "Gris: más de 6 días de anticipación; es un escenario que supone caudales sostenidos y no incluye "
                        "la lluvia futura. " + emis_txt).font = F(size=9, italic=True)
    wr.freeze_panes = "A6"

    # gráfico: observado (30 días) + último pronóstico (14 días)
    g0 = fin + 24          # debajo del gráfico (que va en la fila fin+3 y ocupa ~19 filas)
    wr.cell(g0, 1, "Datos del gráfico").font = F(bold=True, size=9, color="7F7F7F")
    gcab = ["Fecha", "Observado", "M5 El Niño", "P5", "P95", "Machine learning", "INA oficial"]
    for j, t in enumerate(gcab, 1):
        wr.cell(g0 + 1, j, t).font = F(bold=True, size=9)
    obs30 = obs[-30:]
    ult_m5 = ult_de.get("M5 El Niño", (None, {}))[1]
    ult_ml = ult_de.get("ML", (None, {}))[1]
    ult_ina = ult_de.get("INA", (None, {}))[1]
    fechas_g = [f for f, _ in obs30] + [(base_f + timedelta(days=k)).isoformat() for k in range(1, HZ + 1)]
    fechas_g = sorted(set(fechas_g))
    hobs = dict(obs)
    for r_, f in enumerate(fechas_g, g0 + 2):
        wr.cell(r_, 1, _d(f)).number_format = "dd/mm"
        if f in hobs and f >= obs30[0][0]:
            wr.cell(r_, 2, hobs[f]).number_format = FMT_H
        for j, (dic, idx) in enumerate(((ult_m5, 4), (ult_m5, 5), (ult_m5, 6), (ult_ml, 4), (ult_ina, 4)), 3):
            if f in dic and dic[f][idx] is not None:
                wr.cell(r_, j, round(dic[f][idx], 2)).number_format = FMT_H
        if f == base_f.isoformat() and f in hobs:          # une la curva observada con los pronósticos
            for j in (3, 4, 5, 6, 7):
                if wr.cell(r_, j).value is None:
                    wr.cell(r_, j, hobs[f]).number_format = FMT_H
        for j in range(1, 8):
            wr.cell(r_, j).font = F(size=9, color="7F7F7F")
    g1 = g0 + 1 + len(fechas_g)
    ch = LineChart()
    ch.title = "Altura en Barranqueras: observada y pronosticada"
    ch.y_axis.title = "Altura (m)"; ch.x_axis.title = None
    ch.y_axis.number_format = "0.0"; ch.x_axis.number_format = "dd/mm"
    ch.height, ch.width = 9, 24
    ch.add_data(Reference(wr, min_col=2, max_col=7, min_row=g0 + 1, max_row=g1), titles_from_data=True)
    ch.set_categories(Reference(wr, min_col=1, min_row=g0 + 2, max_row=g1))
    estilos = [("000000", 28000, None), ("16507A", 22000, "dash"), ("9DC3E6", 12000, "sysDot"),
               ("9DC3E6", 12000, "sysDot"), ("0A7F3F", 19000, "sysDash"), ("EB6834", 19000, None)]
    for s, (col, w, dash) in zip(ch.series, estilos):
        s.graphicalProperties.line.solidFill = col
        s.graphicalProperties.line.width = w
        if dash:
            s.graphicalProperties.line.dashStyle = dash
        s.smooth = False
    ch.y_axis.delete = False; ch.x_axis.delete = False
    vals = [h for _, h in obs30] + [v[5] for v in ult_m5.values() if v[5] is not None]
    ch.y_axis.scaling.min = max(0, int(min(vals) - 0.5))
    ch.y_axis.scaling.max = int(max([h for _, h in obs30] + [v[6] for v in ult_m5.values() if v[6] is not None]
                                    + [v[4] for v in ult_ina.values() if v[4] is not None] + [alerta]) + 1)
    ina_s = ch.series[5]                      # el INA publica pocos días: puntos sin línea
    ina_s.marker.symbol = "diamond"; ina_s.marker.size = 7
    ina_s.marker.graphicalProperties.solidFill = "EB6834"; ina_s.graphicalProperties.line.noFill = True
    wr.add_chart(ch, f"A{fin + 3}")

    # ---------------------------------------------------------------- Próximos 5 días (hoja con gráfico propio)
    w5 = wb.create_sheet("Próximos 5 días", 1)
    w5["A1"] = "Pronóstico de altura del río Paraná en Barranqueras — próximos 5 días"
    w5["A1"].font = F(bold=True, size=14, color="16507A")
    w5["A2"] = (f"Desde la última altura observada ({f'{h_ult:.2f}'.replace('.', ',')} m del {_d(t_ult):%d/%m/%Y}). "
                "Pronósticos del último día de emisión de cada método; niveles de alerta y evacuación de Resumen!O6:O7.")
    w5["A2"].font = F(size=10, italic=True, color="595959")
    cab5 = ["Fecha", "Día", "Anticipación (días)", "Observado (m)", "M5 El Niño (m)", "Banda P5 (m)", "Banda P95 (m)",
            "M5 general (m)", "Machine learning (m)", "INA oficial (m)", "Alerta (m)", "Evacuación (m)"]
    _cab(w5, 4, cab5, [11, 6, 11, 11, 11, 10, 10, 11, 12, 10, 9, 11])
    w5.row_dimensions[4].height = 30
    verde = "008000"
    # fila 5: hoy (observado; une las curvas con el dato medido)
    w5.cell(5, 1, _d(t_ult)).number_format = FMT_F
    w5.cell(5, 2, DIAS_SEM[_d(t_ult).weekday()]); w5.cell(5, 3, 0)
    w5.cell(5, 4, h_ult).number_format = FMT_H
    for j in (5, 6, 7, 8, 9):
        w5.cell(5, j, "=$D$5").number_format = FMT_H
    for k in range(1, 6):
        i, src = 5 + k, 5 + k                     # en Resumen el día k está en la fila 5+k
        w5.cell(i, 1, f"=Resumen!A{src}").number_format = FMT_F
        w5.cell(i, 2, f"=Resumen!B{src}"); w5.cell(i, 3, f"=Resumen!C{src}")
        w5.cell(i, 4, obs_de(f"A{i}")).number_format = FMT_H
        f_ = (base_f + timedelta(days=k)).isoformat()
        for j, (dic, idx) in ((5, (ult_m5, 4)), (6, (ult_m5, 5)), (7, (ult_m5, 6)),
                              (8, (ult_de.get("M5 general", (None, {}))[1], 4)), (9, (ult_ml, 4)), (10, (ult_ina, 4))):
            if f_ in dic and dic[f_][idx] is not None:       # dato del pronóstico; celda vacía si el método no lo publicó
                w5.cell(i, j, round(dic[f_][idx], 2)).number_format = FMT_H
    for i in range(5, 11):
        w5.cell(i, 11, "=Resumen!$O$7").number_format = FMT_H
        w5.cell(i, 12, "=Resumen!$O$6").number_format = FMT_H
        for j in range(1, 13):
            cc = w5.cell(i, j); cc.border = LINEA
            cc.font = F(bold=(j == 5), color=verde if (i > 5 and j <= 3) or j >= 11 else None)
    w5.cell(5, 4).font = F(bold=True)
    # resumen en texto (fórmulas)
    w5["A12"] = "Variación prevista a 5 días (M5 El Niño):"; w5["A12"].font = F(bold=True)
    w5["E12"] = "=IFERROR(E10-D5,\"\")"; w5["E12"].number_format = '+0.00" m";-0.00" m"'; w5["E12"].font = F(bold=True)
    w5["A13"] = "Altura máxima en los 5 días (banda P95):"; w5["A13"].font = F(bold=True)
    w5["E13"] = "=IFERROR(MAX(G6:G10),\"\")"; w5["E13"].number_format = '0.00" m"'; w5["E13"].font = F(bold=True)
    w5["A14"] = "Margen hasta la alerta (desde la banda P95):"; w5["A14"].font = F(bold=True)
    w5["E14"] = "=IFERROR(K5-E13,\"\")"; w5["E14"].number_format = '0.00" m"'; w5["E14"].font = F(bold=True)
    w5["A15"] = ("Verde: vínculo a la hoja Resumen. Celda vacía: ese método no publicó valor para ese día (el INA publica "
                 "solo algunos días). A 5 días el error típico de M5 es de unos 30 cm; la banda P5–P95 lo muestra.")
    w5["A15"].font = F(size=9, italic=True, color="595959")
    # gráfico
    c5 = LineChart()
    c5.title = "Barranqueras: altura pronosticada para los próximos 5 días"
    c5.y_axis.title = "Altura (m)"; c5.y_axis.number_format = "0.00"; c5.x_axis.number_format = "dd/mm"
    c5.height, c5.width = 10, 24
    c5.add_data(Reference(w5, min_col=5, max_col=10, min_row=4, max_row=10), titles_from_data=True)
    v5 = [v for d_ in (ult_m5, ult_ml, ult_ina) for f_, v in d_.items()
          if base_f.isoformat() < f_ <= (base_f + timedelta(days=5)).isoformat()]
    hi5 = max([h_ult] + [v[6] if v[6] is not None else v[4] for v in v5 if v[4] is not None])
    lo5 = min([h_ult] + [v[5] if v[5] is not None else v[4] for v in v5 if v[4] is not None])
    con_niveles = hi5 >= alerta - 1.0           # las líneas de alerta solo si el pronóstico se acerca
    if con_niveles:
        c5.add_data(Reference(w5, min_col=11, max_col=12, min_row=4, max_row=10), titles_from_data=True)
    c5.set_categories(Reference(w5, min_col=1, min_row=5, max_row=10))
    est5 = [("16507A", 32000, None, "circle"), ("9DC3E6", 15000, "sysDot", None), ("9DC3E6", 15000, "sysDot", None),
            ("7F7F7F", 19000, "dash", "triangle"), ("0A7F3F", 22000, "sysDash", "square"), ("EB6834", 0, None, "diamond"),
            ("C98500", 15000, "dash", None), ("D23C3B", 15000, "dash", None)]
    for s, (col, w, dash, mk) in zip(c5.series, est5):
        if w:
            s.graphicalProperties.line.solidFill = col; s.graphicalProperties.line.width = w
            if dash:
                s.graphicalProperties.line.dashStyle = dash
        else:
            s.graphicalProperties.line.noFill = True
        if mk:
            s.marker.symbol = mk; s.marker.size = 8 if mk == "diamond" else 6
            s.marker.graphicalProperties.solidFill = col; s.marker.graphicalProperties.line.solidFill = col
        else:
            s.marker.symbol = "none"
        s.smooth = False
    from openpyxl.chart.label import DataLabelList
    lab = c5.series[0]
    lab.dLbls = DataLabelList(); lab.dLbls.position = "t"; lab.dLbls.numFmt = "0.00"
    lab.dLbls.showVal = True
    for a_ in ("showSerName", "showCatName", "showLegendKey", "showPercent", "showBubbleSize", "showLeaderLines"):
        setattr(lab.dLbls, a_, False)
    c5.y_axis.scaling.min = round(max(0, lo5 - 0.3), 1)
    c5.y_axis.scaling.max = round((max(hi5, evac) if con_niveles else hi5) + 0.3, 1)
    c5.y_axis.majorUnit = 0.25 if c5.y_axis.scaling.max - c5.y_axis.scaling.min <= 2.5 else 0.5
    c5.y_axis.delete = False; c5.x_axis.delete = False
    c5.legend.position = "b"
    w5.add_chart(c5, "A17")
    if not con_niveles:
        cm = lambda v: f"{v:.2f}".replace(".", ",")
        w5["A16"] = (f"Alerta ({cm(alerta)} m) y evacuación ({cm(evac)} m) quedan fuera de escala: el valor más alto "
                     f"previsto en los 5 días (incluidas las bandas de error) es {cm(hi5)} m.")
        w5["A16"].font = F(size=9, italic=True, color="595959")
    w5.freeze_panes = "A5"

    # ---------------------------------------------------------------- Canal 16 (relación con el puerto)
    wc = wb.create_sheet("Canal 16", 2)
    wc["A1"] = "Canal 16: nivel pronosticado a partir de la altura en Puerto Barranqueras"
    wc["A1"].font = F(bold=True, size=14, color="16507A")
    wc["A2"] = ("Cota del canal = cota del puerto (41,59 m MOP + altura en Barranqueras) − desnivel puerto–canal. Escala del canal 16 = "
                "cota MOP − 47,34 (su cero está en 47,00 m IGN; MOP = IGN + 0,34). Las celdas amarillas se pueden cambiar y toda la tabla se recalcula.")
    wc["A2"].font = F(size=10, italic=True, color="595959")
    AMA = PatternFill("solid", fgColor="FFFF00")
    params = [("Desnivel puerto − canal (m)", 0.50, "Dato del usuario (18/10/2026): el canal 16 está 50 cm por debajo del puerto. "
               "Ajustar con lecturas simultáneas; en crecida puede variar con la operación de compuertas y bombeo."),
              ("Cero de la escala, cota MOP (m)", 41.59, "Cota MOP (cero del Riachuelo, sistema de las defensas del Gran "
               "Resistencia) del cero de la escala PNA de Barranqueras."),
              ("Cero de la escala del canal 16, cota MOP (m)", 47.34, "Dato del usuario (21/12/2026): el cero de la escala del "
               "canal 16 está en cota 47,00 IGN = 47,34 MOP (el cero de Barranqueras está en 41,59 MOP y 41,25 IGN).")]
    for i, (t, v, nota) in enumerate(params, 4):
        wc.cell(i, 1, t).font = F(bold=True); wc.merge_cells(start_row=i, start_column=1, end_row=i, end_column=3)
        x = wc.cell(i, 4, v); x.number_format = FMT_H; x.font = F(color="0000FF", bold=True); x.fill = AMA
        x.comment = Comment(nota, "servidor")
        wc.cell(i, 5, nota).font = F(size=8, italic=True, color="7F7F7F")
    cabc = ["Fecha", "Día", "Anticipación (días)", "Puerto: M5 El Niño (m)", "Canal 16: lectura de escala (m)",
            "Canal 16: cota MOP (m)", "Cota MOP mín. P5 (m)", "Cota MOP máx. P95 (m)", "Cota MOP según M5 general (m)",
            "Cota MOP según ML (m)", "Cota MOP según INA (m)"]
    _cab(wc, 8, cabc, [11, 6, 11, 12, 12, 12, 11, 11, 13, 12, 12])
    wc.row_dimensions[8].height = 44
    # fila 9: hoy (altura observada en el puerto)
    wc.cell(9, 1, _d(t_ult)).number_format = FMT_F
    wc.cell(9, 2, DIAS_SEM[_d(t_ult).weekday()]); wc.cell(9, 3, 0)
    wc.cell(9, 4, f"=INDEX({OBS_H},MATCH(MAX({OBS_F}),{OBS_F},0))").number_format = FMT_H
    nivel = lambda ref: f'=IF({ref}="","",{ref}-$D$4+$D$5-$D$6)'
    cota = lambda ref, cero="$D$5": f'=IF({ref}="","",{ref}-$D$4+{cero})'
    wc.cell(9, 5, nivel("D9")).number_format = FMT_H
    wc.cell(9, 6, cota("D9")).number_format = FMT_H
    for k in range(1, HZ + 1):
        i, src = 9 + k, 5 + k                       # en Resumen el día k está en la fila 5+k
        wc.cell(i, 1, f"=Resumen!A{src}").number_format = FMT_F
        wc.cell(i, 2, f"=Resumen!B{src}"); wc.cell(i, 3, f"=Resumen!C{src}")
        wc.cell(i, 4, f'=IF(Resumen!D{src}="","",Resumen!D{src})').number_format = FMT_H
        wc.cell(i, 5, nivel(f"D{i}")).number_format = FMT_H
        wc.cell(i, 6, cota(f"D{i}")).number_format = FMT_H
        for j, col in ((7, "E"), (8, "F"), (9, "G"), (10, "H"), (11, "I")):
            wc.cell(i, j, cota(f"Resumen!{col}{src}")).number_format = FMT_H
    for i in range(9, 10 + HZ):
        for j in range(1, 12):
            cc = wc.cell(i, j); cc.border = LINEA
            cc.font = F(bold=(j == 6), color=("008000" if (i > 9 and j in (1, 2, 3, 4)) else None))
            if i - 9 > 6:
                cc.fill = ESC
    wc.cell(9, 4).font = F(bold=True)
    finc = 9 + HZ
    wc.cell(finc + 1, 1, "Fila de hoy: altura observada en el puerto. Verde: vínculo a la hoja Resumen. Gris: más de 6 días "
                         "(escenario). Celda vacía: ese método no publicó valor para ese día.").font = F(size=9, italic=True)
    # referencia: cotas del canal cuando el puerto está en alerta y en evacuación
    wc.cell(finc + 3, 1, "Referencia: nivel del canal 16 con el puerto en los niveles del protocolo").font = F(bold=True)
    for j, t in ((1, "Nivel en el puerto"), (4, "Altura puerto (m)"), (5, "Canal 16 escala (m)"),
                 (6, "Canal 16 cota MOP (m)")):
        cc = wc.cell(finc + 4, j, t); cc.font = F(bold=True, color="FFFFFF"); cc.fill = AZUL
        cc.alignment = Alignment(horizontal="center", wrap_text=True)
    wc.merge_cells(start_row=finc + 4, start_column=1, end_row=finc + 4, end_column=3)
    wc.row_dimensions[finc + 4].height = 44
    for r_, (t, ref) in enumerate((("Alerta", "Resumen!$O$7"), ("Evacuación", "Resumen!$O$6")), finc + 5):
        wc.cell(r_, 1, t).font = F(bold=True)
        wc.cell(r_, 4, f"={ref}").number_format = FMT_H
        wc.cell(r_, 5, f"=D{r_}-$D$4+$D$5-$D$6").number_format = FMT_H
        wc.cell(r_, 6, f"=D{r_}-$D$4+$D$5").number_format = FMT_H
        for j in (4, 5, 6):
            wc.cell(r_, j).font = F(color="008000" if j == 4 else None, bold=(j == 6)); wc.cell(r_, j).border = LINEA
    # gráfico: cota MOP del canal 16, hoy + 7 días
    cg = LineChart()
    cg.title = "Canal 16: cota MOP pronosticada (hoy y próximos 7 días)"
    cg.y_axis.title = "Cota MOP (m)"; cg.y_axis.number_format = "0.00"; cg.x_axis.number_format = "dd/mm"
    cg.height, cg.width = 9, 24
    cg.add_data(Reference(wc, min_col=6, max_col=8, min_row=8, max_row=16), titles_from_data=True)
    cg.set_categories(Reference(wc, min_col=1, min_row=9, max_row=16))
    for s, (col, w, dash, mk) in zip(cg.series, (("16507A", 32000, None, "circle"), ("9DC3E6", 15000, "sysDot", None),
                                                 ("9DC3E6", 15000, "sysDot", None))):
        s.graphicalProperties.line.solidFill = col; s.graphicalProperties.line.width = w
        if dash:
            s.graphicalProperties.line.dashStyle = dash
        s.marker.symbol = mk or "none"
        if mk:
            s.marker.size = 6; s.marker.graphicalProperties.solidFill = col; s.marker.graphicalProperties.line.solidFill = col
        s.smooth = False
    from openpyxl.chart.label import DataLabelList
    cg.series[0].dLbls = DataLabelList(); cg.series[0].dLbls.showVal = True; cg.series[0].dLbls.position = "t"
    cg.series[0].dLbls.numFmt = "0.00"
    for a_ in ("showSerName", "showCatName", "showLegendKey", "showPercent", "showBubbleSize", "showLeaderLines"):
        setattr(cg.series[0].dLbls, a_, False)
    cg.y_axis.delete = False; cg.x_axis.delete = False; cg.legend.position = "b"
    _v7 = [h_ult] + [x for f_, v in ult_m5.items() if base_f.isoformat() < f_ <= (base_f + timedelta(days=7)).isoformat()
                     for x in (v[5], v[6]) if x is not None]
    cg.y_axis.scaling.min = round(min(_v7) - 0.50 + 41.59 - 0.3, 1)     # escala con los valores por defecto
    cg.y_axis.scaling.max = round(max(_v7) - 0.50 + 41.59 + 0.3, 1)
    wc.add_chart(cg, f"A{finc + 9}")
    wc.freeze_panes = "A9"

    # ---------------------------------------------------------------- Notas
    wn = wb.create_sheet("Notas")
    notas = [
        ("Qué es este archivo", "El servidor lo reescribe al final de cada actualización. Guarda todos los pronósticos "
         "emitidos para Barranqueras y los compara con la altura que efectivamente se midió."),
        ("M5", "Ecuación en cascada Itaipú + Iguazú → Yacyretá → Barranqueras + Paraguay, con los caudales del día "
         "sostenidos (escenario «sin cambios»). Banda P5–P95: error real de los pronósticos 2019–2026."),
        ("Machine learning", "Pronóstico operativo (LightGBM + ecuación Lasso) del día de emisión, si se corrió."),
        ("INA oficial", "Pronóstico del INA para Barranqueras (medio, mínimo y máximo) descargado en la actualización."),
        ("Persistencia", "Repetir la altura del día de emisión. Es la vara para saber si un método aporta."),
        ("Emisión", "Fecha de la última altura observada con la que se calculó el pronóstico."),
        ("Reconstruido", "Pronóstico M5 calculado después, para fechas anteriores a que existiera este archivo, usando solo "
         "los datos que había hasta ese día. Se muestra en cursiva."),
        ("Más de 6 días", "Escenario: desde el día 7, M5 ya no supera a la persistencia porque depende de la lluvia futura."),
        ("Niveles", "Alerta 6,00 m · evacuación 6,50 m · aguas bajas 1,93 m (hoja Resumen, celdas O6:O8)."),
        ("Cotas", "Sistema MOP (cero del Riachuelo): cota MOP = 41,59 + altura de la escala de Barranqueras."),
        ("Canal 16", "Hoja «Canal 16»: nivel del canal = altura del puerto − desnivel (0,50 m por defecto, celda D4) y sus "
         "su cota MOP, para cada día del pronóstico. El desnivel y el cero de la escala se pueden cambiar."),
    ]
    wn.column_dimensions["A"].width = 18; wn.column_dimensions["B"].width = 110
    for i, (a, b) in enumerate(notas, 1):
        wn.cell(i, 1, a).font = F(bold=True)
        wn.cell(i, 2, b).font = F(); wn.cell(i, 2).alignment = Alignment(wrap_text=True, vertical="top")
        wn.cell(i, 1).alignment = Alignment(vertical="top")

    for ws in wb.worksheets:
        for fila in ws.iter_rows():
            for cc in fila:
                if cc.value is not None and (cc.font is None or cc.font.name != FUENTE):
                    cc.font = F(bold=cc.font.b if cc.font else False, italic=cc.font.i if cc.font else False,
                                size=cc.font.sz if cc.font and cc.font.sz else 10,
                                color=cc.font.color if cc.font else None)
    wb.save(destino)
    return f"{len(emis)} emisiones, {sum(1 for r in filas if r[1] != 'Persistencia')} pronósticos diarios"
