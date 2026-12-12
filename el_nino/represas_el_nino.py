"""
Alturas máximas en Barranqueras durante El Niño antes y después de Itaipú y Yacyretá (1906–2026).
ENSO: ONI oficial de NOAA desde 1950; 1906–1949 con Niño 3.4 HadISST1 (NOAA PSL), media móvil de 3 meses,
sin tendencia lineal 1900–1955 (aproximación al ONI). El Niño: ≥ +0,5 durante ≥ 5 trimestres móviles.
Ventana hidrológica de cada episodio: desde su inicio hasta 5 meses después de su final (los picos llegan hasta
5 meses después del máximo del ONI). Datos: INA/PNA, Barranqueras (lecturas desde 1906) y caudal en Corrientes (desde 1904).
"""
from pathlib import Path
import numpy as np, pandas as pd, json
AQ = Path(__file__).resolve().parent; AB = AQ.parent; OUT = AQ / "resultados"
S = ['DJF','JFM','FMA','MAM','AMJ','MJJ','JJA','JAS','ASO','SON','OND','NDJ']

def enso():
    oni = {}
    for txt in [open(AQ/'enso_largo.txt').read(), open(AQ/'oni.txt').read()]:
        for r in txt.strip().split(';'):
            p = r.split(','); oni[pd.Timestamp(int(p[1]), S.index(p[0]) + 1, 1)] = float(p[-1])
    oni = pd.Series(oni).sort_index()
    h = {}
    for r in open(AQ/'hadisst_1900_1955.txt').read().strip().split(';'):
        p = r.split(',')
        for m in range(12): h[pd.Timestamp(int(p[0]), m + 1, 1)] = float(p[m + 1])
    h = pd.Series(h).sort_index()
    t = np.arange(len(h)); h = h - np.polyval(np.polyfit(t, h.values, 1), t)       # sin tendencia
    h3 = h.rolling(3, center=True).mean()
    idx = pd.concat([h3[:'1949-12-01'], oni['1950-01-01':]]).dropna()
    return idx

def episodios(idx):
    n = idx >= 0.5; run = (n != n.shift()).cumsum(); L = n.groupby(run).transform('size'); ev = n & (L >= 5)
    eps = [(g.index.min(), g.index.max(), float(g.max())) for _, g in idx[ev].groupby(run[ev])]
    eps.append((pd.Timestamp('2026-05-01'), pd.Timestamp('2026-10-01'), float(idx.iloc[-1])))   # en curso
    return [e for e in eps if e[0] >= pd.Timestamp('1906-01-01')]

def periodo(fecha):
    if fecha < pd.Timestamp('1960-01-01'): return '1) 1906–1959 natural'
    if fecha < pd.Timestamp('1982-10-13'): return '2) 1960–1982 embalses alto Paraná, sin Itaipú'
    if fecha < pd.Timestamp('1994-09-01'): return '3) 1982–1994 con Itaipú'
    return '4) 1994–2026 Itaipú + Yacyretá'

def main():
    d = pd.read_csv(AB/'datos/INA_PNA_Barranqueras_H_Corrientes_Q_historico.csv', parse_dates=['fecha'], index_col='fecha')
    u = pd.read_csv(AB/'datos/serie_integrada_diaria_2000_2026.csv', parse_dates=['fecha'], index_col='fecha')
    H = d.H_Barranqueras.combine_first(u.H_Barranqueras); Q = d.Q_Corrientes.where(d.Q_Corrientes > 0).combine_first(u.Q_Corrientes)   # ceros = sin dato
    Q['2022-01-01':'2023-12-31'] = np.nan                       # caudal 2022–2023 inconsistente con las alturas
    idx = enso(); idx.to_csv(OUT/'indice_ENSO_1900_2026.csv', header=['ONI'])
    filas = []
    for a, b, mx in episodios(idx):
        w = slice(a, b + pd.offsets.MonthEnd(6))
        h = H[w]; q = Q[w]
        if h.notna().sum() < 100: continue
        filas.append({'episodio': f'{a:%Y-%m}/{b:%Y-%m}' if b.year < 2026 else '2026 en curso', 'ONI_max': round(mx, 2),
                      'intensidad': 'fuerte' if mx >= 1.5 else 'moderado' if mx >= 1.0 else 'débil',
                      'periodo': periodo(h.idxmax()), 'H_max_m': round(h.max(), 2), 'fecha_pico': h.idxmax().date(),
                      'Q_max_Corrientes': round(q.max()) if q.notna().sum() > 30 else None, 'dias_H_6m': int((h >= 6).sum()), 'dias_H_6_5m': int((h >= 6.5).sum())})
    t = pd.DataFrame(filas); t.to_csv(OUT/'El_Nino_picos_por_periodo_1906_2026.csv', index=False)
    pd.set_option('display.width', 220); print(t.to_string(index=False))
    tt = t[t.episodio != '2026 en curso']
    g = tt.groupby('periodo').agg(episodios=('H_max_m', 'size'), ONI_medio=('ONI_max', 'mean'), H_max_mediana=('H_max_m', 'median'),
                                  H_max_media=('H_max_m', 'mean'), Q_max_media=('Q_max_Corrientes', 'mean'),
                                  supera_6m_pct=('H_max_m', lambda x: 100 * (x >= 6).mean()), supera_6_5m_pct=('H_max_m', lambda x: 100 * (x >= 6.5).mean()),
                                  dias_6m_medio=('dias_H_6m', 'mean')).round(2)
    print('\n', g.to_string())
    # relación pico–intensidad por período (regresión simple H_max ~ ONI)
    from numpy.polynomial import polynomial as P
    reg = {}
    for per, s in tt.groupby('periodo'):
        if len(s) >= 3:
            c = np.polyfit(s.ONI_max, s.H_max_m, 1); reg[per] = {'pendiente_m_por_ONI': round(c[0], 2), 'H_con_ONI_1_5': round(np.polyval(c, 1.5), 2), 'n': len(s)}
    print('\nH máx esperado con ONI 1,5 (regresión por período):', json.dumps(reg, ensure_ascii=False, indent=1))
    # residuo respecto de la relación de todo el siglo: ¿después de las represas el pico es mayor o menor para un mismo ONI?
    c = np.polyfit(tt.ONI_max, tt.H_max_m, 1); tt = tt.assign(residuo=tt.H_max_m - np.polyval(c, tt.ONI_max))
    print('\nResiduo medio del pico (m) respecto de la relación ONI–pico de todo el período:\n', tt.groupby('periodo').residuo.agg(['mean', 'count']).round(2).to_string())
    # curva altura–caudal: altura media para Q 28–32 mil m3/s por período (cambios del cauce/remanso)
    df = pd.DataFrame({'H': H, 'Q': Q})[:'2021-12-31'].dropna(); df['per'] = [periodo(x) for x in df.index]
    hq = {}
    for qq in [20000, 30000, 40000]:
        m = df[(df.Q > qq * .95) & (df.Q < qq * 1.05)]
        hq[qq] = m.groupby('per').H.median().round(2).to_dict()
    print('\nAltura mediana en Barranqueras para un mismo caudal en Corrientes:', json.dumps(hq, ensure_ascii=False, indent=1))
    # máximos anuales de todos los años, por período
    am = H.groupby(H.index.year).max(); am = am[am.index < 2026]
    print('\nMáximo anual medio (todos los años):', {p: round(am[[periodo(pd.Timestamp(y, 6, 1)) == p for y in am.index]].mean(), 2) for p in sorted(set(periodo(pd.Timestamp(y, 6, 1)) for y in am.index))})
    json.dump({'resumen_por_periodo': g.reset_index().to_dict('records'), 'regresion': reg, 'H_para_mismo_Q': {str(k): v for k, v in hq.items()},
               'residuo_por_periodo': tt.groupby('periodo').residuo.mean().round(2).to_dict()}, open(OUT/'represas_el_nino.json', 'w'), indent=1, ensure_ascii=False, default=str)

if __name__ == '__main__':
    main()
