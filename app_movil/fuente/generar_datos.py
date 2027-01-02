"""Genera docs/data.json para la app del celular a partir de la base del servidor (datos/barranqueras.db).
Lo usa GitHub Actions después de  servidor/servidor_barranqueras.py --actualizar."""
import json, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2] if (Path(__file__).resolve().parents[2] / "servidor").exists() else Path.cwd()
sys.path.insert(0, str(RAIZ / "servidor"))
import servidor_barranqueras as S  # noqa: E402

def _puerto(c, d, fecha, hora):
    """Altura del puerto de Barranqueras a esa hora: lectura con hora más cercana (±8 h) o, si no hay, la del día."""
    import sqlite3
    t = datetime.fromisoformat(f"{fecha}T{hora or '12:00'}")
    try:
        cand = c.execute("SELECT fecha, hora, valor FROM lecturas WHERE columna='H_Barranqueras' AND hora NOT LIKE '~%' "
                         "AND hora<>'00:00' AND fecha BETWEEN ? AND ?", ((t - timedelta(days=1)).date().isoformat(),
                         (t + timedelta(days=1)).date().isoformat())).fetchall()
        cand = [(abs((datetime.fromisoformat(f"{x[0]}T{x[1]}") - t).total_seconds()), x) for x in cand]
        cand = [x for x in cand if x[0] <= 8 * 3600]
        if cand:
            x = min(cand)[1]
            return x[2], f"{x[0]} {x[1]}"
    except sqlite3.OperationalError:
        pass
    if fecha in d["D"]["fechas"]:
        return d["D"]["H"][d["D"]["fechas"].index(fecha)], f"{fecha} (valor del día)"
    return None, None


def canal16(d):
    """Lecturas de la escala del Canal 16 del lado del río Paraná (datos/canal16_escala.csv), ya pasadas a la escala del
    puerto de Barranqueras (cero 41,43 IGN = 41,80 MOP), con la altura del puerto a esa hora."""
    import csv, sqlite3
    f = RAIZ / "datos" / "canal16_escala.csv"
    if not f.exists():
        return []
    out = []
    with sqlite3.connect(S.DB) as c:
        for r in csv.DictReader(f.open(encoding="utf-8")):
            fecha, hora, v = r["fecha"], (r.get("hora") or "").strip(), float(r["altura_barranqueras"])
            puerto, fp = _puerto(c, d, fecha, hora)
            out.append({"f": fecha, "h": hora, "v": v, "puerto": puerto, "puerto_ref": fp, "nota": r.get("nota", "")})
    return out


def lluvia_canal16():
    """Lluvia diaria para el gráfico del Canal 16 (datos/lluvia_canal16.csv: fecha, mm, fuente, nota)."""
    import csv
    f = RAIZ / "datos" / "lluvia_canal16.csv"
    if not f.exists():
        return []
    return [{"f": r["fecha"], "mm": float(r["mm"]), "fuente": r.get("fuente", ""), "nota": r.get("nota", "")}
            for r in csv.DictReader(f.open(encoding="utf-8")) if (r.get("mm") or "").strip()]


def canal16_defendido(d, lado_rio):
    """Escala del lado defendido (Av. Urquiza y Arribalzaga; datos/canal16_defendido.csv, cotas MOP), pasada a la escala
    de Barranqueras, con el nivel del lado del Paraná a esa hora (interpolado entre lecturas, o la más cercana ±24 h)
    y la altura del puerto."""
    import csv, sqlite3
    f = RAIZ / "datos" / "canal16_defendido.csv"
    if not f.exists():
        return []
    ts = lambda fe, ho: datetime.fromisoformat(f"{fe}T{ho or '12:00'}").timestamp()
    rio = sorted((ts(x["f"], x["h"]), x["v"]) for x in lado_rio)
    out = []
    with sqlite3.connect(S.DB) as c:
        for r in csv.DictReader(f.open(encoding="utf-8")):
            fecha, hora, mop = r["fecha"], (r.get("hora") or "").strip(), float(r["cota_mop"])
            v = round(mop - 41.80, 2); t = ts(fecha, hora)
            lr = None
            for (t1, v1), (t2, v2) in zip(rio, rio[1:]):
                if t1 <= t <= t2:
                    lr = v1 + (v2 - v1) * (t - t1) / (t2 - t1) if t2 > t1 else v1
            if lr is None and rio:
                tt, vv = min(rio, key=lambda x: abs(x[0] - t))
                if abs(tt - t) <= 86400:
                    lr = vv
            puerto, fp = _puerto(c, d, fecha, hora)
            out.append({"f": fecha, "h": hora, "v": v, "mop": mop, "lectura": float(r["lectura_escala"] or 0),
                        "rio": None if lr is None else round(lr, 2), "puerto": puerto, "puerto_ref": fp, "nota": r.get("nota", "")})
    return out


def main(destino=None):
    S.inicializar()
    d = S.datos_api()
    d["generado"] = datetime.now(timezone(timedelta(hours=-3))).isoformat(timespec="minutes")
    try:
        import parte_hidrometrico as PH
        d["parte"] = PH.construir(d)
    except Exception as e:
        print("parte hidrométrico: no se pudo armar", e)
    try:
        d["canal16"] = canal16(d)
        d["canal16_def"] = canal16_defendido(d, d["canal16"])
        d["lluvia_canal16"] = lluvia_canal16()
    except Exception as e:
        print("canal 16: no se pudieron leer las lecturas", e)
    try:                                                         # validación de los métodos Neural y Árboles
        import csv as _csv
        fm = RAIZ / "ml" / "resultados" / "D_familias_RMSE.csv"
        if not fm.exists():
            fm = RAIZ / "ml" / "resultados" / "C_neural_arboles_RMSE.csv"
        if fm.exists():
            d["ml_metodos"] = [{k: (float(v) if k != "horizonte_dias" else int(v)) for k, v in r.items()
                                if k == "horizonte_dias" or (k.startswith("RMSE_") and not k.endswith("_sobre_6m"))} for r in _csv.DictReader(fm.open(encoding="utf-8"))]
    except Exception as e:
        print("métodos neural y árboles: no se pudo leer la validación", e)
    destino = Path(destino) if destino else RAIZ / "docs" / "data.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"data.json: altura {d['D']['H'][-1]} m del {d['t0']}, ML {len(d['ML'])} días, INA {len(d['INA'])} valores → {destino}")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
