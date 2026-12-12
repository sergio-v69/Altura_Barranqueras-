"""Picos mensuales de Barranqueras en cada El Niño (1906–2026): altura máxima de cada mes, jul del año de inicio
a sep del año siguiente (año hidrológico centrado en el máximo del ONI)."""
from pathlib import Path
import numpy as np, pandas as pd, json
AQ = Path(__file__).resolve().parent; AB = AQ.parent; OUT = AQ / "resultados"
from represas_el_nino import enso, episodios, periodo
MES = ['jul','ago','sep','oct','nov','dic','ene','feb','mar','abr','may','jun','jul+','ago+','sep+']

d = pd.read_csv(AB/'datos/INA_PNA_Barranqueras_H_Corrientes_Q_historico.csv', parse_dates=['fecha'], index_col='fecha')
u = pd.read_csv(AB/'datos/serie_integrada_diaria_2000_2026.csv', parse_dates=['fecha'], index_col='fecha')
H = d.H_Barranqueras.combine_first(u.H_Barranqueras)
Hm = H.resample('MS').max(); Hn = H.resample('MS').count()
idx = enso()
filas, oni_f = [], []
# meses dentro de un episodio El Niño
enm = pd.Series(False, idx.index)
for a_, b_, _ in episodios(idx): enm[a_:b_] = True
enm = enm.reindex(pd.date_range(enm.index.min(), '2027-12-01', freq='MS'), fill_value=False); enm['2026-05-01':] = True
for y0 in range(1906, 2027):
    nucleo = pd.date_range(f'{y0}-09-01', f'{y0+1}-02-01', freq='MS')        # sep–feb: núcleo del fenómeno
    if enm.reindex(nucleo).fillna(False).sum() < 3: continue
    meses = pd.date_range(f'{y0}-07-01', periods=15, freq='MS')
    o = idx.reindex(pd.date_range(f'{y0}-07-01', f'{y0+1}-06-01', freq='MS')); mx = o.max(); pico_oni = idx.reindex(nucleo).idxmax() if idx.reindex(nucleo).notna().any() else o.idxmax()
    fila = {'episodio': f'{y0}-{(y0+1)%100:02d}', 'ONI_max': round(mx, 2), 'mes_max_ONI': f'{pico_oni:%Y-%m}',
            'intensidad': 'fuerte' if mx >= 1.5 else 'moderado' if mx >= 1.0 else 'débil', 'periodo': periodo(pd.Timestamp(y0, 12, 1))[3:]}
    for m, k in zip(meses, MES):
        fila[k] = round(Hm.get(m, np.nan), 2) if Hn.get(m, 0) >= 15 else np.nan
        oni_f.append({'episodio': fila['episodio'], 'mes': k, 'ONI': round(idx.get(m, np.nan), 2)})
    v = pd.Series({k: fila[k] for k in MES[:12]}).dropna()                    # pico dentro del año hidrológico jul–jun
    if len(v):
        fila['mes_pico'] = v.idxmax(); fila['H_pico_m'] = v.max()
        fila['retraso_pico_vs_ONI_meses'] = MES.index(v.idxmax()) - list(meses).index(pico_oni)
        fila['meses_sobre_6m'] = int((v >= 6).sum()); fila['meses_sobre_6_5m'] = int((v >= 6.5).sum())
    filas.append(fila)
t = pd.DataFrame(filas)
t.to_csv(OUT/'El_Nino_maximos_mensuales_Barranqueras.csv', index=False)
pd.DataFrame(oni_f).pivot(index='episodio', columns='mes', values='ONI')[MES].to_csv(OUT/'El_Nino_ONI_mensual_por_episodio.csv')
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 30)
print(t[['episodio', 'ONI_max', 'mes_max_ONI'] + MES + ['mes_pico', 'H_pico_m', 'retraso_pico_vs_ONI_meses']].to_string(index=False))
# climatología mensual
todos = H.resample('MS').max().to_frame('H'); todos['m'] = todos.index.month
cal = {7: 'jul', 8: 'ago', 9: 'sep', 10: 'oct', 11: 'nov', 12: 'dic', 1: 'ene', 2: 'feb', 3: 'mar', 4: 'abr', 5: 'may', 6: 'jun'}
res = {}
tt = t[t.episodio != '2026-27']
for nombre, s in [('El Niño fuerte', tt[tt.intensidad == 'fuerte']), ('Todos los El Niño', tt)]:
    res[nombre] = {k: {'mediana': round(s[k].median(), 2), 'pct_sobre_6m': round(100 * (s[k] >= 6).mean()), 'pct_sobre_6_5m': round(100 * (s[k] >= 6.5).mean()), 'n': int(s[k].notna().sum())} for k in MES[:12]}
res['Todos los años 1906–2025'] = {cal[m]: {'mediana': round(todos[(todos.m == m) & (todos.index.year < 2026)].H.median(), 2),
                                            'pct_sobre_6m': round(100 * (todos[(todos.m == m) & (todos.index.year < 2026)].H >= 6).mean())} for m in [7,8,9,10,11,12,1,2,3,4,5,6]}
c = pd.DataFrame({n: {k: v['mediana'] for k, v in r.items()} for n, r in res.items()}).loc[MES[:12]]
p6 = pd.DataFrame({n: {k: v['pct_sobre_6m'] for k, v in r.items()} for n, r in res.items()}).loc[MES[:12]]
print('\nMediana del máximo mensual (m):\n', c.to_string()); print('\n% de años con el máximo mensual ≥ 6 m:\n', p6.to_string())
print('\nMes del pico (episodios fuertes):', tt[tt.intensidad == 'fuerte'].mes_pico.value_counts().to_dict())
print('Mes del pico (todos):', tt.mes_pico.value_counts().to_dict())
print('Retraso pico H respecto del máximo del ONI (meses): mediana', tt.retraso_pico_vs_ONI_meses.median(), ' rango', tt.retraso_pico_vs_ONI_meses.min(), tt.retraso_pico_vs_ONI_meses.max())
# 2026 frente a los El Niño fuertes al mismo mes
r26 = t[t.episodio == '2026-27'].iloc[0]
f = tt[tt.intensidad == 'fuerte']
print('\n2026 jul–oct:', {k: r26[k] for k in ['jul', 'ago', 'sep', 'oct']})
print('Fuertes, sep y pico posterior:', f[['episodio', 'sep', 'oct', 'H_pico_m', 'mes_pico']].to_string(index=False))
json.dump({'climatologia_mediana': c.to_dict(), 'pct_sobre_6m': p6.to_dict()}, open(OUT/'El_Nino_climatologia_mensual.json', 'w'), indent=1, ensure_ascii=False)
