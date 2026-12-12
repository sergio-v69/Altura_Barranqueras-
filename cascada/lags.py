import json, numpy as np, pandas as pd
from pathlib import Path
B=Path(__file__).resolve().parents[1]
d=pd.read_csv(B/'datos/serie_integrada_diaria_2000_2026.csv',parse_dates=['fecha'],index_col='fecha').asfreq('D')
ons=pd.read_csv(B/'datos/ONS_Jupia_PortoPrimavera_Itaipu_2000_2026.csv',parse_dates=['fecha'],index_col='fecha')
d['Q_Itaipu_afl']=ons.Q_Itaipu_afl
def xc(a,b,maxl=20,win=7):
    x=d[a].interpolate(limit=3); y=d[b].interpolate(limit=3)
    dx=(x-x.shift(win)); dy=(y-y.shift(win))
    r=[dx.shift(L).corr(dy) for L in range(0,maxl+1)]
    return int(np.nanargmax(r)), round(float(np.nanmax(r)),3)
pares=[('Q_Jupia_def','Q_PPrimavera_def'),('Q_PPrimavera_def','Q_Itaipu_afl'),('Q_Jupia_def','Q_Itaipu_afl'),
 ('Q_Itaipu_def','Q_Yacyreta_af'),('Q_Andresito','Q_Yacyreta_af'),('Q_Yacyreta_af','Q_Yacyreta_ef'),
 ('Q_Yacyreta_ef','Q_Corrientes'),('Q_Yacyreta_ef','H_Barranqueras'),('Q_Itaipu_def','H_Barranqueras'),('Q_Andresito','H_Barranqueras'),
 ('Q_PPrimavera_def','H_Barranqueras'),('Q_Jupia_def','H_Barranqueras'),('Q_Pilcomayo','H_Barranqueras'),('H_Corrientes','H_Barranqueras')]
for a,b in pares: print(f'{a:18s} -> {b:16s} lag {xc(a,b)}')
