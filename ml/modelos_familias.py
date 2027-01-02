"""
Más familias de aprendizaje automático y enfoques híbridos para pronosticar la altura en Barranqueras a 1–7 días.
Se suman a LightGBM (ml/pronostico_operativo.py) y a Neural y Árboles (ml/modelos_neural_arboles.py):

  · SVR      — regresión de vectores de soporte con kernel radial (RBF). Curvas suaves; buena generalización.
  · GPR      — proceso gaussiano (kriging temporal) con media lineal y kernel RBF anisótropo + ruido blanco sobre 13
               variables clave. Entrega la media y su
               incertidumbre de forma nativa (banda del 90 % = ±1,645 σ, con un factor de
               calibración que sale de la validación). Por costo (O(n³)) se entrena con los
               últimos 3.000 días con dato; el kernel se ajusta con 2006–2018 y después queda fijo.
  · CatBoost — impulso de gradiente (boosting) con la estación del año como variable categórica.
  · Híbrido  — modelo físico + aprendizaje automático: la ecuación física M1b da el cambio de altura con los
               caudales ya medidos (tránsito Muskingum + curva H–Q, conserva la masa) y una red neuronal aprende
               solo el error residual. Si la red no aporta, queda la física. (No es una PINN de Saint-Venant.)
  · ANFIS    — sistema neuro-difuso tipo Takagi-Sugeno: 10 reglas difusas (agrupamiento k-means, funciones de
               pertenencia gaussianas) sobre 8 variables clave, y consecuentes lineales ajustados por mínimos
               cuadrados (aprendizaje híbrido de ANFIS).

Mismas variables que LightGBM (ml_iter2.features2) y misma validación walk-forward 2019–2026 (cada 1 de enero
se reentrena con todo lo anterior). Las bandas del 90 % salen de los errores de validación (excepto GPR: nativa).
El PROMEDIO de todos los modelos (LightGBM, Neural, Árboles, SVR, GPR, CatBoost, Híbrido, ANFIS) se evalúa igual.

  python ml/modelos_familias.py --validar     → ml/resultados/D_familias_*.csv / .json (≈40–60 min)
  python ml/modelos_familias.py --operativo   → ml/resultados/pronostico_familias.json (≈3–6 min)
"""
import json, sys, time, warnings
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.cluster import KMeans
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import RBF, WhiteKernel, ConstantKernel
from sklearn.impute import SimpleImputer
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVR

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ml_barranqueras import cargar, HZ, SEED, OUT, YEARS          # noqa: E402
from ml_iter2 import features2                                   # noqa: E402
from pronostico_operativo import parametros                      # noqa: E402
warnings.filterwarnings("ignore")

RES = OUT / "D_familias_resumen.json"
MODELOS = ["SVR", "GPR", "CatBoost", "Hibrido", "ANFIS"]
NOMBRES = {"LightGBM": "LightGBM", "Neural": "Neural", "Arboles": "Árboles", "SVR": "SVR", "GPR": "GPR",
           "CatBoost": "CatBoost", "Hibrido": "Híbrido física + red", "ANFIS": "ANFIS", "Promedio": "Promedio de todos"}
N_GPR = 3000
VARS_ANFIS = ["dH_1", "dH_3", "dM1b", "Ita_tend7", "gap_Ita", "dQYaf_3", "dH_Corrientes_1", "dQ_Yacyreta_ef_3"]


# ------------------------------------------------------------------ modelos
class ModSVR:
    def __init__(self, C=3.0, eps=0.02): self.m = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), SVR(C=C, epsilon=eps, gamma="scale"))
    def fit(self, X, y): self.m.fit(X, y); return self
    def predict(self, X): return self.m.predict(X)


VARS_GPR = ["H", "dH_1", "dH_2", "dH_3", "dM1b", "Ita_tend7", "gap_Ita", "dH_ItaIbate_1", "dH_Corrientes_1",
            "dH_Formosa_1", "dQYaf_1", "dQYaf_3", "dQ_Yacyreta_ef_3"]


class ModGPR:
    """Proceso gaussiano con media lineal (Ridge) y kernel RBF anisótropo (una escala por variable) + ruido."""
    def __init__(self, kernel=None):
        from sklearn.linear_model import Ridge
        self.kernel = kernel; self.imp = SimpleImputer(strategy="median"); self.sc = StandardScaler(); self.lin = Ridge(alpha=1.0)
    def _z(self, X, fit=False):
        A = X[VARS_GPR]
        return self.sc.fit_transform(self.imp.fit_transform(A)) if fit else self.sc.transform(self.imp.transform(A))
    def fit(self, X, y):
        X, y = X.iloc[-N_GPR:], y.iloc[-N_GPR:]
        Z = self._z(X, True); self.lin.fit(Z, y.values); r = y.values - self.lin.predict(Z)
        k = self.kernel or (ConstantKernel(0.5, (1e-2, 10)) * RBF(np.full(len(VARS_GPR), 3.0), (0.3, 100.0)) + WhiteKernel(0.3, (1e-3, 1.0)))
        self.g = GaussianProcessRegressor(k, normalize_y=True, optimizer=None if self.kernel else "fmin_l_bfgs_b",
                                          random_state=SEED).fit(Z, r)
        self.kernel = self.g.kernel_; return self
    def predict(self, X, std=False):
        Z = self._z(X); m, s = self.g.predict(Z, return_std=True); m = m + self.lin.predict(Z)
        return (m, s) if std else m


class ModCat:
    def __init__(self):
        from catboost import CatBoostRegressor
        self.m = CatBoostRegressor(iterations=600, depth=6, learning_rate=0.05, l2_leaf_reg=3, verbose=0, random_seed=SEED,
                                   thread_count=-1, cat_features=["estacion"])
    @staticmethod
    def _x(X):
        X = X.copy(); m = X.index.month
        X["estacion"] = np.select([np.isin(m, [12, 1, 2]), np.isin(m, [3, 4, 5]), np.isin(m, [6, 7, 8])], ["verano", "otoño", "invierno"], "primavera")
        return X
    def fit(self, X, y): self.m.fit(self._x(X), y); return self
    def predict(self, X): return self.m.predict(self._x(X))


class ModHibrido:
    """Física (incremento M1b con caudales medidos, columna dM1b) + red neuronal sobre el residuo."""
    def __init__(self):
        self.r = [make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                                MLPRegressor(hidden_layer_sizes=(32,), alpha=1e-2, max_iter=400, early_stopping=True,
                                             n_iter_no_change=20, random_state=s)) for s in (SEED, 11, 23)]
    def fit(self, X, y):
        f = X.dM1b.fillna(0); [m.fit(X, y - f) for m in self.r]; return self
    def predict(self, X):
        return X.dM1b.fillna(0).values + np.mean([m.predict(X) for m in self.r], axis=0)


class ModANFIS:
    """Takagi-Sugeno de primer orden: reglas por k-means, pertenencias gaussianas, consecuentes lineales por mínimos cuadrados."""
    def __init__(self, k=10, ridge=1e-2): self.k, self.ridge = k, ridge
    def _z(self, X): return (self.imp.transform(X[VARS_ANFIS]) - self.mu) / self.sd
    def _fuerzas(self, Z):
        d2 = ((Z[:, None, :] - self.c[None]) ** 2 / (2 * self.s[None] ** 2)).sum(-1)
        w = np.exp(-d2); return w / np.clip(w.sum(1, keepdims=True), 1e-12, None)
    def _diseno(self, Z):
        w = self._fuerzas(Z); Za = np.hstack([Z, np.ones((len(Z), 1))])
        return (w[:, :, None] * Za[:, None, :]).reshape(len(Z), -1)
    def fit(self, X, y):
        self.imp = SimpleImputer(strategy="median").fit(X[VARS_ANFIS]); A = self.imp.transform(X[VARS_ANFIS])
        self.mu, self.sd = A.mean(0), A.std(0) + 1e-9; Z = (A - self.mu) / self.sd
        km = KMeans(self.k, n_init=5, random_state=SEED).fit(Z); self.c = km.cluster_centers_
        self.s = np.array([Z[km.labels_ == i].std(0) + 0.3 for i in range(self.k)])
        M = self._diseno(Z); self.b = np.linalg.solve(M.T @ M + self.ridge * np.eye(M.shape[1]), M.T @ y.values); return self
    def predict(self, X): return self._diseno(self._z(X)) @ self.b
    def reglas(self):
        """Texto de cada regla: nombre lingüístico de su centro en cada variable."""
        et = lambda v: "muy bajo" if v < -1 else "bajo" if v < -0.35 else "medio" if v < 0.35 else "alto" if v < 1 else "muy alto"
        return [" y ".join(f"{n} {et(v)}" for n, v in zip(VARS_ANFIS, c)) for c in self.c]


def fabricar(nombre, kern=None):
    return {"SVR": ModSVR, "CatBoost": ModCat, "Hibrido": ModHibrido, "ANFIS": ModANFIS}[nombre]() if nombre != "GPR" else ModGPR(kern)


# ------------------------------------------------------------------ validación
def validar():
    t_ini = time.time(); d = cargar(); pb, _ = parametros()
    filas, resumen = [], {"metodo": "SVR, GPR, CatBoost, Híbrido física + red, ANFIS", "horizontes": {}}
    for h in HZ:
        X = features2(d, pb, h); y = d.H.shift(-h) - d.H
        # kernel del GPR: se ajusta una vez con 2006–2018
        k_tr = (d.index >= "2006-01-01") & (d.index <= "2018-12-31") & y.notna() & X.H.notna()
        kern = ModGPR().fit(X[k_tr].iloc[-1500:], y[k_tr].iloc[-1500:]).kernel
        P = pd.DataFrame(index=d.index, columns=MODELOS + ["GPR_sd"], dtype=float)
        for yy in YEARS:
            tr = (d.index >= "2006-01-01") & (d.index <= f"{yy-1}-12-31") & y.notna() & X.H.notna()
            te = (d.index.year == yy) & X.H.notna()
            if not te.any(): continue
            for n in MODELOS:
                m = fabricar(n, kern).fit(X[tr], y[tr])
                if n == "GPR":
                    mu, sd = m.predict(X[te], std=True); P.loc[te, "GPR"] = mu; P.loc[te, "GPR_sd"] = sd
                else:
                    P.loc[te, n] = m.predict(X[te])
            print(f"  h={h} {yy} ({time.time() - t_ini:.0f} s)", flush=True)
        C = pd.read_csv(OUT / f"C_predicciones_h{h}.csv", parse_dates=[0], index_col=0).reindex(d.index)
        T = pd.concat([C[["LightGBM", "Neural", "Arboles"]], P[MODELOS]], axis=1)
        ok = (d.index.year >= YEARS[0]) & y.notna() & T.notna().all(axis=1)
        T["Promedio"] = T.mean(axis=1)
        e = {k: (T[k] - y)[ok] for k in T} | {"Persistencia": (-y)[ok]}
        fila = {"horizonte_dias": h, "n": int(ok.sum())}
        for k, v in e.items():
            fila[f"RMSE_{k}"] = round(float(np.sqrt((v ** 2).mean())), 4)
        alto = (d.H >= 6.0)[ok]
        for k in T:
            fila[f"RMSE_{k}_sobre_6m"] = round(float(np.sqrt((e[k][alto] ** 2).mean())), 4)
        cal = float(((y[ok] - P.GPR[ok]).abs() / P.GPR_sd[ok]).quantile(0.90) / 1.645)       # calibración de la banda nativa
        fila["factor_banda_GPR"] = round(cal, 3)
        z = 1.645 * P.GPR_sd[ok]; fila["cobertura90_GPR_nativa"] = round(float(((y[ok] >= P.GPR[ok] - z) & (y[ok] <= P.GPR[ok] + z)).mean()), 3)
        filas.append(fila)
        resumen["horizontes"][str(h)] = {"gpr_kernel": str(kern), "gpr_factor_banda": round(cal, 3), "gpr_kernel_params": {k: (v.tolist() if hasattr(v, "tolist") else float(v)) for k, v in kern.get_params().items()
                                                               if isinstance(v, (int, float, np.ndarray))},
                                         "errores": {k: [round(float(e[k].quantile(.05)), 4), round(float(e[k].quantile(.95)), 4)] for k in T}}
        T.assign(GPR_sd=P.GPR_sd, y=y)[ok].to_csv(OUT / f"D_predicciones_h{h}.csv", float_format="%.4f")
        print(f"h={h}: " + " · ".join(f"{k} {fila['RMSE_' + k]:.3f}" for k in list(T) + ["Persistencia"]) +
              f" · cobertura GPR {fila['cobertura90_GPR_nativa']:.0%}", flush=True)
    t = pd.DataFrame(filas); t.to_csv(OUT / "D_familias_RMSE.csv", index=False)
    resumen["segundos"] = round(time.time() - t_ini); resumen["tabla"] = filas
    json.dump(resumen, open(RES, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(t.to_string(index=False))


# ------------------------------------------------------------------ pronóstico operativo
def kernel_guardado(r):
    p = r["gpr_kernel_params"]
    return (ConstantKernel(p["k1__k1__constant_value"], "fixed") * RBF(np.array(p["k1__k2__length_scale"]), "fixed")
            + WhiteKernel(p["k2__noise_level"], "fixed"))


def operativo():
    t_ini = time.time(); d = cargar(); pb, _ = parametros()
    R = json.load(open(RES, encoding="utf-8"))["horizontes"]
    t0 = d.H.last_valid_index(); H0 = float(d.H[t0]); sal = {n: [] for n in MODELOS}; reglas = None
    for h in HZ:
        X = features2(d, pb, h); y = d.H.shift(-h) - d.H; r = R[str(h)]
        ok = (d.index >= "2006-01-01") & y.notna() & X.H.notna(); x = X.loc[[t0]]
        f = (t0 + pd.Timedelta(days=h)).date().isoformat()
        for n in MODELOS:
            try:
                m = fabricar(n, kernel_guardado(r) if n == "GPR" else None).fit(X[ok], y[ok])
                if n == "GPR":
                    mu, sd = m.predict(x, std=True); p = float(mu[0]); z = 1.645 * float(sd[0]) * r.get("gpr_factor_banda", 1.0)
                    lo, hi = p - z, p + z
                else:
                    p = float(m.predict(x)[0]); q = r["errores"][n]; lo, hi = p + q[0], p + q[1]
                if n == "ANFIS" and h == 1: reglas = m.reglas()
                sal[n].append({"fecha": f, "h": h, "m": round(H0 + p, 3), "lo": round(H0 + min(lo, p - .02), 3), "hi": round(H0 + max(hi, p + .02), 3)})
            except Exception as ex:
                print(f"  {n} h={h}: {ex}", flush=True)
        print(f"  h={h}: " + " · ".join(f"{n} {sal[n][-1]['m']:.2f}" for n in MODELOS if sal[n] and sal[n][-1]["h"] == h), flush=True)
    out = {"emision": t0.date().isoformat(), "altura_inicial_m": H0, "segundos": round(time.time() - t_ini, 1),
           "modelos": sal, "reglas_ANFIS_h1": reglas,
           "errores_promedio": {h: R[h]["errores"]["Promedio"] for h in R}}
    json.dump(out, open(OUT / "pronostico_familias.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"Pronóstico de las familias emitido con datos al {t0.date()} ({out['segundos']} s)")


if __name__ == "__main__":
    validar() if "--validar" in sys.argv else operativo()
