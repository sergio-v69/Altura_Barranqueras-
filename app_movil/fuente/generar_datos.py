"""Genera docs/data.json para la app del celular a partir de la base del servidor (datos/barranqueras.db).
Lo usa GitHub Actions después de  servidor/servidor_barranqueras.py --actualizar."""
import json, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2] if (Path(__file__).resolve().parents[2] / "servidor").exists() else Path.cwd()
sys.path.insert(0, str(RAIZ / "servidor"))
import servidor_barranqueras as S  # noqa: E402

def main(destino=None):
    S.inicializar()
    d = S.datos_api()
    d["generado"] = datetime.now(timezone(timedelta(hours=-3))).isoformat(timespec="minutes")
    try:
        import parte_hidrometrico as PH
        d["parte"] = PH.construir(d)
    except Exception as e:
        print("parte hidrométrico: no se pudo armar", e)
    destino = Path(destino) if destino else RAIZ / "docs" / "data.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"data.json: altura {d['D']['H'][-1]} m del {d['t0']}, ML {len(d['ML'])} días, INA {len(d['INA'])} valores → {destino}")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
