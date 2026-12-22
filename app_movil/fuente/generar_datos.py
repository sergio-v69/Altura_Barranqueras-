"""Genera docs/data.json para la app del celular a partir de la base del servidor (datos/barranqueras.db).
Lo usa GitHub Actions después de  servidor/servidor_barranqueras.py --actualizar."""
import json, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2] if (Path(__file__).resolve().parents[2] / "servidor").exists() else Path.cwd()
sys.path.insert(0, str(RAIZ / "servidor"))
import servidor_barranqueras as S  # noqa: E402

def canal16(d):
    """Lecturas de la escala del Canal 16 (datos/canal16_escala.csv), ya pasadas a la escala del puerto de Barranqueras
    (cero 41,43 IGN), con la altura del puerto a esa hora: lectura con hora más cercana (±8 h) o, si no hay, la del día."""
    import csv, sqlite3
    f = RAIZ / "datos" / "canal16_escala.csv"
    if not f.exists():
        return []
    out = []
    with sqlite3.connect(S.DB) as c:
        for r in csv.DictReader(f.open(encoding="utf-8")):
            fecha, hora, v = r["fecha"], (r.get("hora") or "").strip(), float(r["altura_barranqueras"])
            t = datetime.fromisoformat(f"{fecha}T{hora or '12:00'}")
            puerto = fp = None
            try:
                cand = c.execute("SELECT fecha, hora, valor FROM lecturas WHERE columna='H_Barranqueras' AND hora NOT LIKE '~%' "
                                 "AND hora<>'00:00' AND fecha BETWEEN ? AND ?", ((t - timedelta(days=1)).date().isoformat(),
                                 (t + timedelta(days=1)).date().isoformat())).fetchall()
                cand = [(abs((datetime.fromisoformat(f"{x[0]}T{x[1]}") - t).total_seconds()), x) for x in cand]
                cand = [x for x in cand if x[0] <= 8 * 3600]
                if cand:
                    x = min(cand)[1]; puerto, fp = x[2], f"{x[0]} {x[1]}"
            except sqlite3.OperationalError:
                pass
            if puerto is None and fecha in d["D"]["fechas"]:
                puerto = d["D"]["H"][d["D"]["fechas"].index(fecha)]; fp = f"{fecha} (valor del día)"
            out.append({"f": fecha, "h": hora, "v": v, "puerto": puerto, "puerto_ref": fp, "nota": r.get("nota", "")})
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
    except Exception as e:
        print("canal 16: no se pudieron leer las lecturas", e)
    destino = Path(destino) if destino else RAIZ / "docs" / "data.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"data.json: altura {d['D']['H'][-1]} m del {d['t0']}, ML {len(d['ML'])} días, INA {len(d['INA'])} valores → {destino}")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
