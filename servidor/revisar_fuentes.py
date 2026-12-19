"""Revisión liviana de las fuentes (cada 2 horas en GitHub): decide si hace falta correr la actualización completa.
Mira la última fecha de las series del INA (Barranqueras, Corrientes, Yacyretá, Paraguay, Iguazú), la emisión del
pronóstico oficial del INA, la altura de copernicus.com.ar, el último TabProno y el último Informe hidrométrico publicados, y las alturas cargadas a
mano (incluye las que manda la PC desde Prefectura). Compara con datos/estado_fuentes.json.
Uso: python servidor/revisar_fuentes.py [--forzar]   → escribe correr=true/false en $GITHUB_OUTPUT."""
import hashlib, json, os, re, sys
from datetime import date, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import servidor_barranqueras as S

ESTADO = S.DAT / "estado_fuentes.json"
SERIES = ["H_Barranqueras", "H_Corrientes", "Q_Yacyreta_ef", "Q_Pilcomayo", "Q_Andresito"]

def firma():
    hoy = date.today(); f = {}
    for col in SERIES:
        sid, raw = S.SERIES_INA[col]
        try:
            a = (hoy - timedelta(days=6)).isoformat(); b = (hoy + timedelta(days=1)).isoformat()
            obs = json.loads(S.bajar(S.A5.format(sid=sid, a=a, b=b), timeout=40, intentos=2))
            f[col] = max((S.fecha_local(o["timestart"]) for o in obs if S.num(o.get("valor")) is not None), default=None)
            if raw and col == "H_Barranqueras":       # día de la última lectura de escala (llega antes que la media diaria)
                r = json.loads(S.bajar(S.A5.format(sid=raw, a=(hoy - timedelta(days=2)).isoformat(), b=b), timeout=40, intentos=1))
                f[col + "_lectura"] = max((S.fecha_local(o["timestart"]) for o in r), default=None)
        except Exception as e:
            f[col] = f"error: {type(e).__name__}"
    try:
        js = json.loads(S.bajar(S.WFS, timeout=60))
        f["ina_pronostico"] = max((ft["properties"].get("fecha_emision") or "" for ft in js.get("features", [])
                                   if ft["properties"].get("estacion_nombre") == "Barranqueras"), default=None)
    except Exception as e:
        f["ina_pronostico"] = f"error: {type(e).__name__}"
    try:
        pag = S.bajar(S.ALERTA_INA, timeout=60).decode("utf-8", "replace")
        f["tabprono"] = max(re.findall(r"TabProno(\d{8})\.pdf", pag), default=None)
        f["cuadro"] = max(re.findall(r"Cuadro_(\d{4}[a-z]{3}\d{2})\.pdf", pag, re.I), default=None)
    except Exception as e:
        f["pagina_alerta"] = f"error: {type(e).__name__}"
    try:
        f["copernicus"] = " ".join(map(str, S.leer_copernicus()))
    except Exception as e:
        f["copernicus"] = f"error: {type(e).__name__}"
    m = S.DAT / "alturas_manuales.csv"
    f["manuales"] = hashlib.md5(m.read_bytes()).hexdigest()[:10] if m.exists() else None
    return f

if __name__ == "__main__":
    forzar = "--forzar" in sys.argv
    nueva = firma(); vieja = json.loads(ESTADO.read_text(encoding="utf-8")).get("firma", {}) if ESTADO.exists() else {}
    cambios = {k: (vieja.get(k), v) for k, v in nueva.items() if not str(v).startswith("error") and vieja.get(k) != v}
    correr = forzar or bool(cambios)
    print("fuentes:", json.dumps(nueva, ensure_ascii=False))
    print("novedades:" if cambios else "sin novedades", json.dumps(cambios, ensure_ascii=False) if cambios else "")
    print("→ actualización completa" + (" (forzada por horario o pedido)" if forzar and not cambios else "") if correr else "→ no hace falta actualizar")
    if correr:   # se guarda la firma nueva; el workflow la sube junto con los datos
        ESTADO.write_text(json.dumps({"revisado": date.today().isoformat(), "firma": {**vieja, **{k: v for k, v in nueva.items() if not str(v).startswith("error")}}},
                                     ensure_ascii=False, indent=1), encoding="utf-8")
    if os.environ.get("GITHUB_OUTPUT"):
        open(os.environ["GITHUB_OUTPUT"], "a").write(f"correr={'true' if correr else 'false'}\n")
