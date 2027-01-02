"""
Servidor local del simulador de altura en Puerto Barranqueras.

  python servidor\\servidor_barranqueras.py            → abre http://127.0.0.1:18642 (puerto fijo del simulador)
  python servidor\\servidor_barranqueras.py --actualizar   → solo actualiza la base y sale (para el Programador de tareas)

Qué hace
  1. Mantiene la base de datos  datos/barranqueras.db  (SQLite). La primera vez la crea a partir de
     datos/serie_integrada_diaria_2000_2026.csv y del último pronóstico oficial del INA guardado.
  2. Sirve el simulador (servidor/index.html) y una API:
        GET  /api/data        últimos 155 días de caudales y alturas + pronósticos ML e INA vigentes
        POST /api/actualizar  descarga los datos del día (en segundo plano) y recalcula el pronóstico
        GET  /api/estado      avance de la actualización
        GET  /descargas/serie_integrada.csv   la serie diaria completa
        GET  /descargas/pronosticos.xlsx      Excel con la evolución día por día de los pronósticos
  3. Actualización:
        INA/PNA (API a5 de alerta.ina.gob.ar): alturas medias diarias de Barranqueras, Corrientes, Itá Ibaté,
            Ituzaingó, Posadas, Formosa, Pto. Bermejo y Pto. Pilcomayo; caudales de Andresito (Iguazú),
            Pto. Pilcomayo (Paraguay), Yacyretá y Corrientes. Si la media diaria del día todavía no está,
            usa las lecturas de escala de ese día.
        ONS (Brasil, datos abiertos): descarga de Itaipú, vertido de Itaipú, Salto Caxias y Baixo Iguaçu.
        INA (ina.gov.ar/alerta): Reporte diario (tabla HTML) e Informe hidrométrico (PDF; la tabla es una imagen y
            se lee por OCR con Tesseract o, si no está, con el OCR de Windows 10/11). Si traen un día más nuevo que
            la API a5, se agrega a la base; si es el mismo día, se comparan los valores. Resultado en
            datos/verificacion_ina.json y en el simulador.
        INA (geoserver): último pronóstico oficial para Barranqueras y Corrientes.
        Machine learning: si están instalados pandas, numpy, scipy, scikit-learn y lightgbm, reentrena y
            pronostica 1–7 días (ml/pronostico_operativo.py, ~1–3 min). Si no, el simulador sigue
            funcionando con M1b, M1 y Montecarlo, que se recalculan en el navegador.

Solo usa la biblioteca estándar de Python 3.8+.
"""
import argparse, csv, json, math, os, re, socket, sqlite3, ssl, struct, subprocess, sys, threading, time, traceback, webbrowser, zlib
import urllib.request, urllib.error, urllib.parse
from datetime import date, datetime, timedelta, timezone
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

for _st in (sys.stdout, sys.stderr):        # la salida redirigida en Windows (cp1252) no admite «→», «≈»…
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

AQUI = Path(__file__).resolve().parent


def _base():
    """Carpeta del proyecto: funciona tanto si el script está en servidor/ como si se copió a la raíz."""
    for c in (AQUI.parent, AQUI, Path.cwd(), Path.cwd().parent):
        if (c / "datos" / "serie_integrada_diaria_2000_2026.csv").exists() or (c / "datos" / "barranqueras.db").exists():
            return c
    return AQUI.parent


BASE = _base()
DAT = BASE / "datos"
CSV_SERIE = DAT / "serie_integrada_diaria_2000_2026.csv"
DB = DAT / "barranqueras.db"
ML_SCRIPT = BASE / "ml" / "pronostico_operativo.py"
ML_JSON = BASE / "ml" / "resultados" / "pronostico_operativo.json"
ML2_SCRIPT = BASE / "ml" / "modelos_neural_arboles.py"                  # métodos Neural y Árboles
ML2_JSON = BASE / "ml" / "resultados" / "pronostico_neural_arboles.json"
ML3_SCRIPT = BASE / "ml" / "modelos_familias.py"                        # SVR, GPR, CatBoost, Híbrido, ANFIS
ML3_JSON = BASE / "ml" / "resultados" / "pronostico_familias.json"
PARAM = BASE / "resultados" / "parametros.json"
INDEX = next((p for p in (BASE / "servidor" / "index.html", AQUI / "index.html") if p.exists()), BASE / "servidor" / "index.html")
DIAS_API = 400   # 1 año de datos previos para los gráficos + 35 días de arranque
PUERTO_FIJO = 18642          # puerto propio del simulador (poco usado); el .bat usa siempre este
UA = {"User-Agent": "Mozilla/5.0 (servidor-barranqueras; SSAH Chaco)", "Accept": "*/*"}

A5 = "https://alerta.ina.gob.ar/a5/obs/puntual/observaciones?series_id={sid}&timestart={a}&timeend={b}"
WFS = ("https://alerta.ina.gob.ar/geoserver/ows?service=WFS&version=1.0.0&request=GetFeature"
       "&typeName=public2:last_prono_public_by_var&outputFormat=application/json")
ONS = "https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/dados_hidrologicos_di/DADOS_HIDROLOGICOS_RES_{y}.csv"

# columna de la base → (serie de medias diarias INA, serie de lecturas/derivada para el último día)
SERIES_INA = {
    "H_Barranqueras": (26262, 20), "H_Corrientes": (26261, 19), "Q_Corrientes": (26616, None),
    "H_ItaIbate": (26258, 16), "H_Ituzaingo": (26257, 15), "H_Posadas": (26256, 14),
    "H_Formosa": (26299, 57), "H_Bermejo": (26300, 58), "H_Pilcomayo": (26297, 55),
    "Q_Pilcomayo": (26652, 904), "Q_Andresito": (26605, 857),
    "Q_Yacyreta_ef": (26685, 937), "Q_Yacyreta_af": (26684, 936),
}
# columna → (embalse ONS, campo)
SERIES_ONS = {
    "Q_Itaipu_def": ("ITAIPU", "val_vazaodefluente"), "Q_Itaipu_vert": ("ITAIPU", "val_vazaovertida"),
    "Q_SaltoCaxias_def": ("SALTO CAXIAS", "val_vazaodefluente"), "Q_BaixoIguacu_def": ("BAIXO IGUACU", "val_vazaodefluente"),
    "Q_Jupia_def": ("JUPIA", "val_vazaodefluente"), "Q_PPrimavera_def": ("PORTO PRIMAVERA", "val_vazaodefluente"),
    # represas agregadas (dic-2026): salida de cada afluente brasileño y del Iguazú alto
    "Q_SaoSimao_def": ("SAO SIMAO", "val_vazaodefluente"), "Q_AguaVermelha_def": ("A. VERMELHA", "val_vazaodefluente"),
    "Q_IlhaSolteira_def": ("I. SOLTEIRA", "val_vazaodefluente"), "Q_TresIrmaos_def": ("TRES IRMAOS", "val_vazaodefluente"),
    "Q_Capivara_def": ("CAPIVARA", "val_vazaodefluente"), "Q_Rosana_def": ("ROSANA", "val_vazaodefluente"),
    "Q_Segredo_def": ("SEGREDO", "val_vazaodefluente"),
    "Q_SaltoSantiago_def": ("SALTO SANTIAGO", "val_vazaodefluente"),
}
# señales aguas arriba que muestra el simulador: (columna, nombre, rama, retardo operativo hacia Barranqueras)
# los retardos de las represas agregadas en dic-2026 son estimados por distancia (≈), no calibrados
SENALES = [("Q_SaoSimao_def", "São Simão", "Paranaíba (Brasil)", "≈12 d"), ("Q_AguaVermelha_def", "Água Vermelha", "Grande (Brasil)", "≈11 d"),
           ("Q_IlhaSolteira_def", "Ilha Solteira", "Paraná alto", "≈10 d"), ("Q_TresIrmaos_def", "Três Irmãos", "Tietê (Brasil)", "≈10 d"),
           ("Q_Jupia_def", "Jupiá", "Paraná alto", "≈9,5 d"), ("Q_Capivara_def", "Capivara", "Paranapanema (Brasil)", "≈8,5 d"),
           ("Q_Rosana_def", "Rosana", "Paranapanema (Brasil)", "≈7,5 d"), ("Q_PPrimavera_def", "Porto Primavera", "Paraná alto", "≈7,5 d"),
           ("Q_Segredo_def", "Segredo", "Iguazú alto", "≈7,5 d"),
           ("Q_SaltoSantiago_def", "Salto Santiago", "Iguazú alto", "≈7 d"), ("Q_SaltoCaxias_def", "Salto Caxias", "Iguazú", "≈6,5 d"),
           ("Q_Itaipu_def", "Itaipú", "Paraná regulado", "5,4 d (50 %)"), ("Q_Andresito", "Iguazú / Andresito", "Iguazú", "5,6 d (50 %)"),
           ("Q_Yacyreta_af", "Yacyretá afluente", "Paraná regulado", "≈4 d"), ("Q_Yacyreta_ef", "Yacyretá efluente", "Paraná regulado", "3,9 d (50 %)"),
           ("Q_Pilcomayo", "Puerto Pilcomayo", "Paraguay inferior", "mismo día"),
           ("H_Bermejo", "Puerto Bermejo (altura, m)", "Paraguay inferior", "mismo día")]

# caudales aguas arriba que se grafican (solo lo medido, sin completar)
AGUAS_ARRIBA = {"QYa": "Q_Yacyreta_af", "QBI": "Q_BaixoIguacu_def", "QSC": "Q_SaltoCaxias_def",
                "QPP": "Q_PPrimavera_def", "QJ": "Q_Jupia_def"}

# red de escalas para seguir el tránsito de la onda (lecturas de Prefectura publicadas por el INA, serie cruda a5),
# de aguas arriba a aguas abajo: (series_id, clave, nombre, río)
RED_ESCALAS = [
    (8, "andresito", "Andresito", "Iguazú"),
    (9, "ptoiguazu", "Pto. Iguazú", "Paraná"), (11, "eldorado", "El Dorado", "Paraná"), (14, "posadas", "Posadas", "Paraná"),
    (15, "ituzaingo", "Ituzaingó", "Paraná"), (16, "itaibate", "Itá Ibaté", "Paraná"), (17, "itati", "Itatí", "Paraná"),
    (18, "pasopatria", "Paso de la Patria", "Paraná"),
    (55, "pilcomayo", "Pto. Pilcomayo", "Paraguay"), (57, "formosa", "Formosa", "Paraguay"), (58, "bermejo", "Pto. Bermejo", "Paraguay"),
    (59, "cerrito", "Isla del Cerrito", "Paraguay"),
    (19, "corrientes", "Corrientes", "Paraná"), (20, "barranqueras", "Barranqueras", "Paraná"), (21, "empedrado", "Empedrado", "Paraná"),
    (22, "bellavista", "Bella Vista", "Paraná"), (23, "goya", "Goya", "Paraná"), (25, "esquina", "Esquina", "Paraná"),
    (26, "lapaz", "La Paz", "Paraná"), (28, "hernandarias", "Hernandarias", "Paraná"), (29, "parana", "Paraná", "Paraná"),
    (30, "santafe", "Santa Fe", "Paraná"), (34, "rosario", "Rosario", "Paraná"),
]

LOCK = threading.Lock()
ESTADO = {"estado": "inactivo", "paso": "", "avance": 0, "log": [], "inicio": None, "fin": None, "resumen": None}


# ------------------------------------------------------------------ utilidades
def log(msg):
    linea = f"{datetime.now():%H:%M:%S}  {msg}"
    print(linea, flush=True)
    with LOCK:
        ESTADO["log"].append(linea)
        ESTADO["log"] = ESTADO["log"][-60:]


def paso(nombre, avance):
    with LOCK:
        ESTADO["paso"], ESTADO["avance"] = nombre, avance
    log(nombre)


def bajar(url, timeout=60, intentos=2):
    ctx = ssl.create_default_context()
    try:
        import certifi                                   # si está instalado, usa sus certificados
        ctx.load_verify_locations(certifi.where())
    except Exception:
        pass
    err = None
    for i in range(intentos):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout, context=ctx) as r:
                return r.read()
        except Exception as e:                           # red caída, 5xx, timeout: reintenta
            err = e
            if isinstance(e, urllib.error.HTTPError) and e.code < 500:
                break                                    # 4xx: no tiene sentido reintentar
            if i + 1 < intentos:
                time.sleep(2)
    raise RuntimeError(f"{type(err).__name__}: {err}")


def fecha_local(ts):
    """timestart del INA → fecha local de Argentina (UTC−3). Sin zona horaria se toma como UTC (formato de la API a5)."""
    m = re.match(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})?)?", str(ts).strip())
    if not m:
        raise ValueError(f"fecha no reconocida: {ts}")
    if m.group(2) is None:
        return m.group(1)
    t = datetime.strptime(f"{m.group(1)} {m.group(2)}:{m.group(3)}:{m.group(4) or '00'}", "%Y-%m-%d %H:%M:%S")
    z = m.group(5)
    if z and z != "Z":
        sg = -1 if z[0] == "-" else 1; z = z[1:].replace(":", "")
        t -= sg * timedelta(hours=int(z[:2]), minutes=int(z[2:]))          # → UTC
    return (t - timedelta(hours=3)).date().isoformat()


def hora_local(ts):
    """timestart del INA → (fecha, "HH:MM") en hora de Argentina (UTC−3); hora None si el dato no la trae."""
    m = re.match(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})?)?", str(ts).strip())
    if not m or m.group(2) is None:
        return (m.group(1) if m else None), None
    t = datetime.strptime(f"{m.group(1)} {m.group(2)}:{m.group(3)}", "%Y-%m-%d %H:%M")
    z = m.group(5)
    if z and z != "Z":
        sg = -1 if z[0] == "-" else 1; z = z[1:].replace(":", "")
        t -= sg * timedelta(hours=int(z[:2]), minutes=int(z[2:]))
    t -= timedelta(hours=3)
    return t.date().isoformat(), t.strftime("%H:%M")


def guardar_lectura(c, fecha, hora, col, valor, fuente):
    """Lecturas puntuales con su hora (para el parte se usa la primera de la mañana). Sin hora: se guarda la hora en que
    se vio el dato, marcada con «~», y solo si el valor cambió respecto de la última lectura de esa fuente ese día."""
    c.execute("CREATE TABLE IF NOT EXISTS lecturas (fecha TEXT, hora TEXT, columna TEXT, valor REAL, fuente TEXT, visto TEXT,"
              " PRIMARY KEY (fecha, hora, columna, fuente))")
    visto = datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%dT%H:%M")
    if hora is None:
        u = c.execute("SELECT valor FROM lecturas WHERE fecha=? AND columna=? AND fuente=? ORDER BY visto DESC LIMIT 1",
                      (fecha, col, fuente)).fetchone()
        if u and abs(u[0] - valor) < 0.005:
            return
        hora = "~" + visto[11:16]
    c.execute("INSERT OR IGNORE INTO lecturas VALUES (?,?,?,?,?,?)", (fecha, hora, col, valor, fuente, visto))


FUENTE_TXT = {"INA": "Prefectura Naval Argentina, vía INA", "copernicus": "Prefectura Naval Argentina, vía copernicus.com.ar",
              "manual": "Prefectura Naval Argentina (carga manual)", "PNA": "Prefectura Naval Argentina"}

def medicion_matutina(c, fecha, col="H_Barranqueras"):
    """Medición para el parte: la primera lectura con hora antes del mediodía (Prefectura vía INA o copernicus.com.ar);
    si no hay, la lectura diaria de Prefectura que publica el INA; si tampoco, la primera lectura del día."""
    try:
        filas = c.execute("SELECT hora, valor, fuente FROM lecturas WHERE fecha=? AND columna=? AND hora<>'00:00'",
                          (fecha, col)).fetchall()
    except sqlite3.OperationalError:
        filas = []
    orden = {"INA": 0, "PNA": 1, "copernicus": 2}
    exactas = sorted([r for r in filas if not r[0].startswith("~")], key=lambda r: (r[0], orden.get(r[2], 3)))
    manana = [r for r in exactas if r[0] < "12:00"]
    def armar(r, aprox=False):
        return {"fecha": fecha, "hora": r[0].lstrip("~"), "hora_aprox": aprox, "valor": round(r[1], 2), "fuente": r[2],
                "fuente_txt": FUENTE_TXT.get(r[2], r[2])}
    if manana:
        return armar(manana[0])
    x = _valor_oficial(c, col, fecha)
    if x is not None:
        return {"fecha": fecha, "hora": None, "hora_aprox": False, "valor": round(x, 2), "fuente": "INA",
                "fuente_txt": "Prefectura Naval Argentina, vía INA (lectura diaria)"}
    if exactas:
        return armar(exactas[0])
    aprox = sorted([r for r in filas if r[0].startswith("~")])
    return armar(aprox[0], True) if aprox else None


def num(v):
    try:
        x = float(str(v).replace(",", "."))
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ base de datos
def conectar():
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def columnas(c):
    return [r[1] for r in c.execute("PRAGMA table_info(serie)")][1:]


def inicializar():
    DAT.mkdir(exist_ok=True)
    with conectar() as c:
        c.execute("CREATE TABLE IF NOT EXISTS pronostico_ina (emision TEXT, estacion TEXT, fecha TEXT, inferior REAL,"
                  " medio REAL, superior REAL, PRIMARY KEY (emision, estacion, fecha))")
        c.execute("CREATE TABLE IF NOT EXISTS pronosticos_emitidos (emision TEXT, metodo TEXT, fecha TEXT, horizonte INTEGER,"
                  " medio REAL, inferior REAL, superior REAL, origen TEXT, creado TEXT, PRIMARY KEY (emision, metodo, fecha))")
        c.execute("CREATE TABLE IF NOT EXISTS actualizaciones (id INTEGER PRIMARY KEY AUTOINCREMENT, inicio TEXT, fin TEXT,"
                  " ok INTEGER, ultima_altura TEXT, detalle TEXT)")
        existe = c.execute("SELECT name FROM sqlite_master WHERE name='serie'").fetchone()
        if not existe:
            if not CSV_SERIE.exists():
                sys.exit(f"No encuentro {CSV_SERIE}. Copiá la carpeta 'datos' completa del proyecto.")
            print(f"Creando la base {DB.name} desde {CSV_SERIE.name} …", flush=True)
            with open(CSV_SERIE, encoding="utf-8") as f:
                rd = csv.reader(f); cab = next(rd)
                cols = cab[1:]
                c.execute("CREATE TABLE serie (fecha TEXT PRIMARY KEY, " + ", ".join(f'"{k}" REAL' for k in cols) + ")")
                c.executemany(f"INSERT INTO serie VALUES ({','.join('?' * len(cab))})",
                              ([r[0]] + [num(v) for v in r[1:]] for r in rd if r))
            ina = sorted(DAT.glob("INA_pronostico_oficial_*.csv"))
            if ina:
                emi = ina[-1].stem.split("_")[-1]
                with open(ina[-1], encoding="utf-8") as f:
                    filas = [r for r in csv.reader(l for l in f if not l.startswith("#"))][1:]
                c.executemany("INSERT OR REPLACE INTO pronostico_ina VALUES (?,?,?,?,?,?)",
                              [(emi, r[0], r[1], num(r[2]), num(r[3]), num(r[4])) for r in filas if len(r) >= 5])
        nuevas = []
        cab_csv = []
        if CSV_SERIE.exists():
            with open(CSV_SERIE, encoding="utf-8") as f:
                cab_csv = next(csv.reader(f))[1:]
        for k in dict.fromkeys(list(SERIES_INA) + list(SERIES_ONS) + cab_csv):   # base de una versión anterior
            if k not in columnas(c):
                c.execute(f'ALTER TABLE serie ADD COLUMN "{k}" REAL'); nuevas.append(k)
            elif c.execute(f'SELECT COUNT("{k}") FROM serie').fetchone()[0] == 0:
                nuevas.append(k)                          # columna vacía: se completa desde el CSV
        if nuevas and CSV_SERIE.exists():                 # trae la historia de las columnas nuevas desde el CSV
            with open(CSV_SERIE, encoding="utf-8") as f:
                rd = csv.reader(f); cab = next(rd); ix = {k: cab.index(k) for k in nuevas if k in cab}
                filas = [(r[0], {k: num(r[i]) for k, i in ix.items()}) for r in rd if r]
            for k in ix:
                guardar(c, k, {fe: v[k] for fe, v in filas if v[k] is not None})
            print("Columnas agregadas a la base:", ", ".join(ix), flush=True)
    n, ult = conectar().execute("SELECT COUNT(*), MAX(fecha) FROM serie WHERE H_Barranqueras IS NOT NULL").fetchone()
    print(f"Base lista: {DB}  ({n} días con altura, última {ult})", flush=True)


def guardar(c, col, valores):
    """valores: {fecha: valor}. Inserta días nuevos y actualiza los existentes (solo con valores no nulos)."""
    if not valores:
        return 0
    c.executemany("INSERT OR IGNORE INTO serie (fecha) VALUES (?)", [(f,) for f in valores])
    c.executemany(f'UPDATE serie SET "{col}"=? WHERE fecha=?', [(v, f) for f, v in valores.items() if v is not None])
    return len(valores)


def ultima_fecha(c, col):
    return c.execute(f'SELECT MAX(fecha) FROM serie WHERE "{col}" IS NOT NULL').fetchone()[0]


def exportar_csv(c):
    cols = columnas(c)
    tmp = CSV_SERIE.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f); w.writerow(["fecha"] + cols)
        for r in c.execute("SELECT * FROM serie ORDER BY fecha"):
            w.writerow([r[0]] + ["" if v is None else ("%.4f" % v).rstrip("0").rstrip(".") for v in list(r)[1:]])
    tmp.replace(CSV_SERIE)


# ------------------------------------------------------------------ descargas
def descargar_ina(c, hoy):
    res, fallas = {}, 0
    for i, (col, (sid, sid_raw)) in enumerate(SERIES_INA.items()):
        if i >= 3 and fallas == 3 and all(str(res[k]).startswith("ERROR") for k in list(res)[:3]):
            res[col] = "ERROR sin conexión"; continue    # las tres primeras fallaron: sin conexión con el INA
        ult = ultima_fecha(c, col) or "2026-01-01"
        a = (date.fromisoformat(ult) - timedelta(days=15)).isoformat()
        b = (hoy + timedelta(days=1)).isoformat()
        try:
            obs = json.loads(bajar(A5.format(sid=sid, a=a, b=b)))
            val = {fecha_local(o["timestart"]): num(o["valor"]) for o in obs}
            val = {f: v for f, v in val.items() if f <= hoy.isoformat() and v is not None}
            extra = 0
            if sid_raw:                                  # último día: media de las lecturas si falta la media diaria
                try:
                    a2 = (hoy - timedelta(days=4)).isoformat()
                    raw = json.loads(bajar(A5.format(sid=sid_raw, a=a2, b=b)))
                    por_dia = {}
                    for o in raw:
                        v = num(o["valor"])
                        if v is not None:
                            por_dia.setdefault(fecha_local(o["timestart"]), []).append(v)
                            if col == "H_Barranqueras":          # lecturas con hora, para el parte
                                fl, hl = hora_local(o["timestart"])
                                if fl and hl and hl != "00:00" and fl <= hoy.isoformat():   # 00:00 = dato diario sin hora
                                    guardar_lectura(c, fl, hl, col, v, "INA")
                    for f, vs in por_dia.items():
                        if f not in val and f <= hoy.isoformat() and f > (max(val) if val else ult):
                            val[f] = round(sum(vs) / len(vs), 3); extra += 1
                except Exception as e:
                    log(f"   {col}: lecturas de escala no disponibles ({e})")
            guardar(c, col, val)
            if col == "H_Barranqueras":
                try:
                    lx = c.execute("SELECT fecha, hora, valor FROM lecturas WHERE columna=? AND fuente='INA' ORDER BY fecha DESC, hora DESC LIMIT 4", (col,)).fetchall()
                    log(f"   {col}: últimas lecturas con hora (INA): " + ", ".join(f"{x[0][8:]}/{x[0][5:7]} {x[1]} {x[2]:.2f}" for x in lx))
                except sqlite3.OperationalError:
                    log(f"   {col}: el INA no trajo lecturas con hora")
            hasta = max(val) if val else "sin datos nuevos"
            res[col] = hasta
            log(f"   {col}: {len(val)} días, hasta {hasta}" + (f" ({extra} con lecturas de escala)" if extra else ""))
        except Exception as e:
            res[col] = f"ERROR {e}"; fallas += 1
            log(f"   {col}: no se pudo descargar ({e})")
            if fallas == 3 and i == 2:
                log("   el INA no responde: se omiten las demás series")
        with LOCK:
            ESTADO["avance"] = 5 + int(45 * (i + 1) / len(SERIES_INA))
    return res



def descargar_red(c, hoy):
    """Lecturas de la red de escalas → media diaria en la tabla alturas_red."""
    c.execute("CREATE TABLE IF NOT EXISTS alturas_red (sid INTEGER, fecha TEXT, h REAL, n INTEGER, PRIMARY KEY (sid, fecha))")
    ok, err = 0, []
    b = (hoy + timedelta(days=1)).isoformat()
    for i, (sid, clave, nom, rio) in enumerate(RED_ESCALAS):
        ult = c.execute("SELECT MAX(fecha) FROM alturas_red WHERE sid=?", (sid,)).fetchone()[0]
        a = (date.fromisoformat(ult) - timedelta(days=3)).isoformat() if ult else (hoy - timedelta(days=400)).isoformat()
        try:
            obs = json.loads(bajar(A5.format(sid=sid, a=a, b=b), timeout=60, intentos=1))
            dia = {}
            for o in obs:
                v = num(o.get("valor"))
                if v is not None and -5 < v < 40:
                    f = fecha_local(o["timestart"])
                    if f <= hoy.isoformat():
                        dia.setdefault(f, []).append(v)
            c.executemany("INSERT OR REPLACE INTO alturas_red VALUES (?,?,?,?)",
                          [(sid, f, round(sum(v) / len(v), 3), len(v)) for f, v in dia.items()])
            ok += 1
        except Exception as e:
            err.append(nom)
            if len(err) == 3 and ok == 0:
                log("   red de escalas: el INA no responde, se omite"); break
    log(f"   red de escalas: {ok}/{len(RED_ESCALAS)} estaciones" + (f" (sin datos: {', '.join(err)})" if err else ""))
    return {"ok": ok, "sin_datos": err}


def transito_onda(c, dias=60):
    """Estado de cada escala de la red: último dato, variaciones, tendencia, pico reciente y si ya está en bajante."""
    if not c.execute("SELECT name FROM sqlite_master WHERE name='alturas_red'").fetchone():
        return None
    fin = c.execute("SELECT MAX(fecha) FROM alturas_red").fetchone()[0]
    if not fin:
        return None
    f0 = date.fromisoformat(fin)
    fechas = [(f0 - timedelta(days=dias - 1 - i)).isoformat() for i in range(dias)]
    est, series = [], {}
    for sid, clave, nom, rio in RED_ESCALAS:
        dd = dict(c.execute("SELECT fecha, h FROM alturas_red WHERE sid=? AND fecha>=?", (sid, fechas[0])).fetchall())
        ser = [dd.get(f) for f in fechas]
        idx = [i for i, v in enumerate(ser) if v is not None]
        if len(idx) < 5:
            continue
        il = idx[-1]
        h = ser[il]
        def antes(n):                                     # valor n días antes del último (o el más cercano previo)
            for j in range(il - n, -1, -1):
                if ser[j] is not None and il - j <= n + 2:
                    return ser[j], il - j
            return None, None
        h1, n1 = antes(1); h3, n3 = antes(3); h7, n7 = antes(7)
        v3 = (h - h3) / n3 if h3 is not None else None    # m/día, promedio de los últimos ~3 días
        tend = "estable" if v3 is None or abs(v3) < 0.02 else ("crece" if v3 > 0 else "baja")
        ventana = [i for i in idx if i >= il - 45]
        ip = max(ventana, key=lambda i: (ser[i], i))
        dias_pico = il - ip
        baja_pico = h - ser[ip]
        if tend == "crece":
            estado = "creciendo"
        elif tend == "baja":
            estado = "bajante"
        elif dias_pico <= 3:
            estado = "en el pico"                          # estacionado junto al máximo reciente
        else:
            estado = "estable"
        est.append({"k": clave, "n": nom, "rio": rio, "f": fechas[il], "h": round(h, 2),
                    "d1": None if h1 is None else round(h - h1, 2), "d3": None if h3 is None else round(h - h3, 2),
                    "d7": None if h7 is None else round(h - h7, 2), "v3": None if v3 is None else round(v3 * 100, 1),
                    "tend": tend, "estado": estado, "pico": {"f": fechas[ip], "h": round(ser[ip], 2), "dias": dias_pico},
                    "desde_pico": round(baja_pico, 2)})
        series[clave] = [None if v is None else round(v, 2) for v in ser]
    return {"fechas": fechas, "estaciones": est, "series": series}


def sin_acentos(t):
    import unicodedata
    return "".join(ch for ch in unicodedata.normalize("NFD", t.strip().upper()) if unicodedata.category(ch) != "Mn")


def descargar_ons(c, hoy):
    res = {}
    cols = columnas(c)
    ults = [ultima_fecha(c, k) if k in cols else None for k in SERIES_ONS]
    ult = min((u or "2000-01-01") for u in ults)          # una represa nueva sin datos → baja la historia desde 2000
    if ult[:4] < str(hoy.year - 1):
        log(f"   ONS: completando la historia desde {ult[:4]} (represas agregadas)")
    for y in range(int(ult[:4]), hoy.year + 1):
        try:
            txt = bajar(ONS.format(y=y), timeout=180).decode("utf-8-sig", errors="replace")
        except Exception as e:
            log(f"   ONS {y}: no se pudo descargar ({e})"); res[str(y)] = f"ERROR {e}"; continue
        filas = txt.splitlines()
        cab = [h.strip().lower() for h in filas[0].split(";")]
        ix = lambda nombre, defecto: cab.index(nombre) if nombre in cab else defecto
        i_nom, i_fec = ix("nom_reservatorio", 6), ix("din_instante", 9)
        datos = {k: {} for k in SERIES_ONS}
        for l in filas[1:]:
            p = l.split(";")
            if len(p) <= i_fec:
                continue
            nom = sin_acentos(p[i_nom])
            for col, (emb, campo) in SERIES_ONS.items():
                if nom == emb:
                    j = ix(campo, {"val_vazaovertida": 15, "val_vazaodefluente": 17}[campo])
                    if j < len(p):
                        v = num(p[j])
                        if v is not None:
                            datos[col][p[i_fec][:10]] = v
        for col, val in datos.items():
            guardar(c, col, val)
            if val:
                res[col] = max(val)
        log(f"   ONS {y}: Itaipú hasta {res.get('Q_Itaipu_def', 'sin datos')}, Salto Caxias hasta {res.get('Q_SaltoCaxias_def', 'sin datos')}")
    return res


def descargar_pronostico_ina(c):
    js = json.loads(bajar(WFS))
    n, emis = 0, None
    for ft in js.get("features", []):
        p = ft.get("properties", {})
        est = p.get("estacion_nombre", "")
        if est not in ("Barranqueras", "Corrientes") or p.get("var_abrev") != "altura":
            continue
        ts = p.get("timeseries")
        ts = json.loads(ts) if isinstance(ts, str) else (ts or [])
        emi = fecha_local(p["fecha_emision"]) if p.get("fecha_emision") else date.today().isoformat()
        por = {}
        for t, v, tipo in ts:
            por.setdefault(fecha_local(t), {})[tipo] = num(v)
        for f, d in por.items():
            c.execute("INSERT OR REPLACE INTO pronostico_ina VALUES (?,?,?,?,?,?)",
                      (emi, est, f, d.get("inferior"), d.get("medio"), d.get("superior"))); n += 1
        if est == "Barranqueras":
            emis = emi
    log(f"   pronóstico oficial INA: emisión {emis or 'no encontrada'}, {n} valores")
    return emis


TABPRONO_JSON = DAT / "tabprono_ultimo.json"

def descargar_tabprono(c):
    """Pronóstico Hidrométrico del Paraná (TabProno, PDF del INA): pronóstico a ~4 y ~11 días con mínimo, central y
    máximo para Corrientes, Barranqueras y el resto del tramo argentino, y la altura de las 0 h del día de emisión."""
    import ina_tabprono as T
    f, pdf, r = T.buscar_y_leer(bajar, DAT / "INA_boletines")
    emi = r["fechas"]["hoy"]
    c.execute("CREATE TABLE IF NOT EXISTS tabprono (emision TEXT, estacion TEXT, hoy REAL, fecha TEXT, minimo REAL, central REAL,"
              " maximo REAL, PRIMARY KEY (emision, estacion, fecha))")
    c.execute("CREATE TABLE IF NOT EXISTS origen (fecha TEXT, columna TEXT, fuente TEXT, valor REAL, PRIMARY KEY (fecha, columna))")
    n = 0
    for est, d in r["filas"].items():
        for k in ("p1", "p2"):
            mi, ce, ma = d[k]
            c.execute("INSERT OR REPLACE INTO tabprono VALUES (?,?,?,?,?,?,?)", (emi, est, d["hoy"], r["fechas"][k], mi, ce, ma)); n += 1
            if est in ("BARRANQUERAS", "CORRIENTES"):
                nom = est.capitalize()
                c.execute("INSERT OR REPLACE INTO pronostico_ina VALUES (?,?,?,?,?,?)", (emi, nom, r["fechas"][k], mi, ce, ma))
        col = T.COL_BASE.get(est)
        if col:                                   # altura de las 0 h: solo si la base no tiene ese día
            x = c.execute(f'SELECT "{col}" FROM serie WHERE fecha=?', (emi,)).fetchone()
            if not x or x[0] is None:
                guardar(c, col, {emi: d["hoy"]})
                c.execute("INSERT OR REPLACE INTO origen VALUES (?,?,?,?)", (emi, col, "INA TabProno (0 h)", d["hoy"]))
                log(f"   TabProno: {col} {emi} = {d['hoy']:.2f} m agregado (dato de las 0 h)")
    b = r["filas"].get("BARRANQUERAS")
    log(f"   TabProno {f}: emisión {emi}, {len(r['filas'])} estaciones"
        + (f"; Barranqueras {r['fechas']['p1']} {b['p1'][1]:.2f} m ({b['p1'][0]:.2f}–{b['p1'][2]:.2f}), {r['fechas']['p2']} {b['p2'][1]:.2f} m" if b else "; Barranqueras no se pudo leer")
        + (f"; filas descartadas: {r['descartadas']}" if r["descartadas"] else ""))
    TABPRONO_JSON.write_text(json.dumps({"archivo": pdf.name, **r}, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"archivo": pdf.name, "emision": emi, "estaciones": len(r["filas"]), "valores": n}


def ml_disponible():
    try:
        r = subprocess.run([sys.executable, "-c", "import pandas, numpy, scipy, sklearn, lightgbm"],
                           capture_output=True, timeout=120)
        return r.returncode == 0
    except Exception:
        return False


def correr_ml():
    if not ML_SCRIPT.exists():
        log("   machine learning: no encuentro ml/pronostico_operativo.py"); return "sin script"
    if not ml_disponible():
        log("   machine learning: faltan bibliotecas (pip install -r servidor\\requirements.txt). Se omite.")
        return "faltan bibliotecas"
    import os
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    p = subprocess.Popen([sys.executable, str(ML_SCRIPT)], cwd=str(BASE / "ml"), stdout=subprocess.PIPE, env=env,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    for linea in p.stdout:
        if linea.strip():
            log("   ML " + linea.rstrip())
        with LOCK:
            ESTADO["avance"] = min(97, ESTADO["avance"] + 3)
    p.wait()
    if p.returncode != 0:
        log("   machine learning: terminó con error (ver líneas anteriores)"); return "error"
    if ML2_SCRIPT.exists() and (BASE / "ml" / "resultados" / "C_neural_arboles_resumen.json").exists():
        p2 = subprocess.Popen([sys.executable, str(ML2_SCRIPT), "--operativo"], cwd=str(BASE / "ml"), stdout=subprocess.PIPE, env=env,
                              stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        for linea in p2.stdout:
            if linea.strip():
                log("   ML2 " + linea.rstrip())
        p2.wait()
        if p2.returncode != 0:
            log("   métodos neural y árboles: terminó con error (se sigue con LightGBM)")
    if ML3_SCRIPT.exists() and (BASE / "ml" / "resultados" / "D_familias_resumen.json").exists():
        p3 = subprocess.Popen([sys.executable, str(ML3_SCRIPT), "--operativo"], cwd=str(BASE / "ml"), stdout=subprocess.PIPE, env=env,
                              stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        for linea in p3.stdout:
            if linea.strip():
                log("   ML3 " + linea.rstrip())
        p3.wait()
        if p3.returncode != 0:
            log("   familias SVR/GPR/CatBoost/Híbrido/ANFIS: terminó con error")
    return "ok"



# ------------------------------------------------------------------ páginas del INA: Reporte diario e Informe hidrométrico
# Se leen en cada actualización para verificar si tienen datos más nuevos que la API a5 y el ONS.
ALERTA_INA = "https://www.ina.gov.ar/alerta/"
REPORTE_DIARIO = "https://alerta.ina.gob.ar/a5/diario/reporte_diario"
BOLETINES = DAT / "INA_boletines"
# estación (nombre normalizado) → (columna de la base, tipo, ¿se usa para completar la base?)
#   Itaipú, Guaíra y Confluencia se guardan aparte: el modelo usa la descarga de Itaipú del ONS (las dos fuentes
#   difieren hasta un 10 %), así que el valor del INA solo se muestra para comparar.
PAG_INA = [("BARRANQUERAS", "H_Barranqueras", "h", True), ("CORRIENTES", "H_Corrientes", "h", True),
           ("PILCOMAYO", "H_Pilcomayo", "h", True), ("FORMOSA", "H_Formosa", "h", True),
           ("ANDRESITO", "Q_Andresito", "q", True), ("YACYRETA AFLUENTE", "Q_Yacyreta_af", "q", True),
           ("YACYRETA EFLUENTE", "Q_Yacyreta_ef", "q", True), ("ITAIPU", "Q_Itaipu_INA", "q", False),
           ("GUAIRA", "Q_Guaira", "q", False), ("CONFLUENCIA", "Q_Confluencia", "q", False)]
COLS_PAGINAS = ["Q_Itaipu_INA", "Q_Guaira", "Q_Confluencia"]
MESES = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8, "sep": 9, "set": 9, "oct": 10, "nov": 11, "dic": 12}
VERIF_JSON = DAT / "verificacion_ina.json"


def _norm(s):
    import unicodedata
    return " ".join("".join(ch for ch in unicodedata.normalize("NFD", s) if unicodedata.category(ch) != "Mn").upper().split())


def _estacion(nombre):
    n = _norm(nombre)
    for clave, col, tipo, usa in PAG_INA:
        if clave in n and not (clave == "CORRIENTES" and "CONFLUENCIA" in n):
            return clave, col, tipo, usa
    return None


def leer_reporte_diario():
    """Tabla 'Situación hidrológica' del Reporte diario (HTML): {columna: (fecha, valor)}."""
    import html as _html
    txt = bajar(REPORTE_DIARIO, timeout=60).decode("utf-8", errors="replace")
    out = {}
    for m in re.finditer(r'<tr data-id="\d+" data-series_id="\d+".*?</tr>', txt, re.S):
        fila = m.group(0)
        nom = re.search(r'data-title="([^"]+)"', fila)
        tit = re.search(r'title="fecha:\s*(\d{2})/(\d{2})/(\d{4})[^"]*?\n\s*([-\d.,]+)\s*([^"]*)"', fila)
        if not (nom and tit):
            continue
        e = _estacion(_html.unescape(nom.group(1)))
        if not e:
            continue
        d, mth, y, val, unidad = tit.groups()
        v = num(val.replace(".", "")) if "m³" in unidad or "m3" in unidad else num(val)
        if v is not None:
            out[e[1]] = (f"{y}-{mth}-{d}", v)
    if not out:
        raise RuntimeError("no se encontró la tabla de situación hidrológica (¿cambió el formato?)")
    return out


def _imagenes_pdf(pdf):
    """Imágenes FlateDecode de un PDF (gris o RGB) sin bibliotecas externas: [(ancho, alto, canales, bytes)]."""
    out = []
    for m in re.finditer(rb'<<((?:(?!stream).){0,800}?)>>\s*stream\r?\n', pdf, re.S):
        d = m.group(1)
        if b"/Image" not in d or b"FlateDecode" not in d:
            continue
        g = lambda k: re.search(rb"/" + k + rb"\s*(\d+)", d)
        if not (g(b"Width") and g(b"Height") and g(b"Length")):
            continue
        w, h, L = int(g(b"Width").group(1)), int(g(b"Height").group(1)), int(g(b"Length").group(1))
        try:
            raw = zlib.decompress(pdf[m.end():m.end() + L])
        except Exception:
            continue
        n = len(raw) // (w * h) if w * h else 0
        if n in (1, 3) and len(raw) == w * h * n:
            out.append((w, h, n, raw))
    return out


def _png_gris(w, h, n, raw, esc=None):
    """PNG en escala de grises ampliado ×esc (vecino más cercano): mejora el OCR de tablas chicas."""
    esc = esc or max(1, min(3, 2500 // max(w, h)))     # el OCR de Windows admite hasta ~2600 px por lado
    filas = []
    for y in range(h):
        f = raw[y * w * n:(y + 1) * w * n]
        gr = f if n == 1 else bytes((f[i] * 299 + f[i + 1] * 587 + f[i + 2] * 114) // 1000 for i in range(0, len(f), 3))
        gr = bytes(b for b in gr for _ in range(esc))
        filas += [gr] * esc
    W, H = w * esc, h * esc
    ch = lambda t, dd: struct.pack(">I", len(dd)) + t + dd + struct.pack(">I", zlib.crc32(t + dd) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 0, 0, 0, 0))
            + ch(b"IDAT", zlib.compress(b"".join(b"\x00" + r for r in filas), 6)) + ch(b"IEND", b""))


PS_OCR = r'''param([string]$p)
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$m = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Esperar($op, $tipo) { $t = $m.MakeGenericMethod($tipo).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }
[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime] | Out-Null
$f = Esperar ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p)) ([Windows.Storage.StorageFile])
$s = Esperar ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$d = Esperar ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
$b = Esperar ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$b = [Windows.Graphics.Imaging.SoftwareBitmap]::Convert($b, [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8)
$e = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($e -eq $null) { [Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime] | Out-Null; $e = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('en-US')) }
if ($e -eq $null) { exit 2 }
$r = Esperar ($e.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult])
foreach ($l in $r.Lines) { foreach ($w in $l.Words) { "{0}`t{1}`t{2}" -f [int]$w.BoundingRect.X, [int]$w.BoundingRect.Y, $w.Text } }
'''


def _ocr_lineas(png):
    """Texto por renglón de una imagen. Usa Tesseract si está instalado; si no, el OCR de Windows 10/11."""
    import tempfile, shutil, os
    tmp = Path(tempfile.mkdtemp(prefix="ina_ocr_"))
    try:
        img = tmp / "tabla.png"; img.write_bytes(png)
        exe = shutil.which("tesseract") or next((p for p in (r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                                                              r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe") if os.path.exists(p)), None)
        pal = []
        if exe:
            r = subprocess.run([exe, str(img), "stdout", "--psm", "6", "tsv"], capture_output=True, timeout=120)
            for l in r.stdout.decode("utf-8", errors="replace").splitlines()[1:]:
                p = l.split("\t")
                if len(p) >= 12 and p[11].strip():
                    pal.append((int(p[6]), int(p[7]) + int(p[9]) // 2, p[11]))
            motor = "Tesseract"
        elif sys.platform.startswith("win"):
            ps = tmp / "ocr.ps1"; ps.write_text(PS_OCR, encoding="utf-8-sig")
            r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps), str(img)],
                               capture_output=True, timeout=120)
            for l in r.stdout.decode("utf-8-sig", errors="replace").splitlines():
                p = l.strip("\ufeff").split("\t")
                if len(p) == 3 and p[2].strip():
                    try:
                        pal.append((int(float(p[0])), int(float(p[1])), p[2]))
                    except ValueError:
                        pass
            motor = "OCR de Windows"
        else:
            raise RuntimeError("no hay OCR disponible (instalar Tesseract)")
        if not pal:
            raise RuntimeError(f"{motor} no devolvió texto")
        # renglones: agrupa por altura (tolerancia ≈ medio renglón)
        pal.sort(key=lambda t: t[1]); filas, act = [], []
        for x, y, t in pal:
            if act and abs(y - act[-1][1]) > 18:
                filas.append(act); act = []
            act.append((x, y, t))
        if act:
            filas.append(act)
        return [" ".join(t for _, _, t in sorted(f)) for f in filas], motor
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _num_ocr(toks, tipo):
    """Primer número de una fila del cuadro, corrigiendo errores típicos del OCR (coma perdida, '4 48')."""
    for i, t in enumerate(toks):
        t = t.strip("|[](){}").replace("O", "0").replace("o", "0")
        if not re.fullmatch(r"-?\d[\d.,]*", t):
            continue
        if tipo == "q":
            v = num(t.replace(".", "").replace(",", ""))
            return v if v and 100 <= v <= 80000 else None
        if "," in t or "." in t:
            v = num(t.replace(",", "."))
        elif re.fullmatch(r"-?\d", t) and i + 1 < len(toks) and re.fullmatch(r"\d{2}", toks[i + 1]):
            v = num(t + "." + toks[i + 1])
        elif re.fullmatch(r"-?\d{3,4}", t):
            v = int(t) / 100
        else:
            v = num(t)
        return v if v is not None and -2 <= v <= 15 else None
    return None


def leer_informe_hidrometrico():
    """Busca en ina.gov.ar/alerta el último 'Informe hidrométrico' (Cuadro_AAAAmesDD.pdf), lo guarda y lee su tabla
    por OCR (la tabla viene como imagen). Devuelve (fecha, {columna: (fecha, valor)}, nota)."""
    pag = bajar(ALERTA_INA, timeout=60).decode("utf-8", errors="replace")
    m = re.search(r'href="([^"]*Cuadro_(\d{4})([a-z]{3})(\d{2})\.pdf)"', pag, re.I)
    if not m:
        raise RuntimeError("no se encontró el enlace al Informe hidrométrico")
    url = urllib.parse.urljoin(ALERTA_INA, m.group(1))
    fecha = f"{m.group(2)}-{MESES[m.group(3).lower()]:02d}-{m.group(4)}"
    pdf = bajar(url, timeout=90)
    BOLETINES.mkdir(parents=True, exist_ok=True)
    (BOLETINES / Path(urllib.parse.urlparse(url).path).name).write_bytes(pdf)
    ims = [i for i in _imagenes_pdf(pdf) if 250 <= i[0] <= 1600 and 150 <= i[1] <= 1200]
    if not ims:
        return fecha, {}, "PDF guardado; no se encontró la imagen de la tabla"
    ult_err = None
    for w, h, n, raw in sorted(ims, key=lambda i: -i[0] * i[1]):
        try:
            lineas, motor = _ocr_lineas(_png_gris(w, h, n, raw))
        except Exception as e:
            ult_err = e; continue
        if not any("BARRANQ" in _norm(l) for l in lineas):
            continue
        out = {}
        for l in lineas:
            e = _estacion(l)
            if not e or e[1] in out:
                continue
            resto = _norm(l).split(e[0], 1)[-1].split()
            v = _num_ocr(resto, e[2])
            if v is not None:
                out[e[1]] = (fecha, v)
        return fecha, out, f"tabla leída con {motor}"
    return fecha, {}, f"PDF guardado; no se pudo leer la tabla ({ult_err or 'OCR sin resultado'})"


def verificar_paginas_ina(c):
    """Compara la última fecha y valor de cada variable en la base (API a5 / ONS) con el Reporte diario y el
    Informe hidrométrico del INA. Si una página trae un día más nuevo, lo agrega a la base."""
    fuentes = {}
    try:
        fuentes["reporte"] = leer_reporte_diario()
        log(f"   Reporte diario: {len(fuentes['reporte'])} estaciones leídas")
    except Exception as e:
        log(f"   Reporte diario: no se pudo leer ({e})")
    nota_inf, fecha_inf = None, None
    try:
        fecha_inf, fuentes["informe"], nota_inf = leer_informe_hidrometrico()
        log(f"   Informe hidrométrico del {fecha_inf}: {nota_inf}" + (f", {len(fuentes['informe'])} valores" if fuentes['informe'] else ""))
    except Exception as e:
        nota_inf = f"no se pudo descargar ({e})"; log(f"   Informe hidrométrico: {nota_inf}")
    for k in COLS_PAGINAS:
        if k not in columnas(c):
            c.execute(f'ALTER TABLE serie ADD COLUMN "{k}" REAL')
    c.execute("CREATE TABLE IF NOT EXISTS origen (fecha TEXT, columna TEXT, fuente TEXT, valor REAL, PRIMARY KEY (fecha, columna))")
    filas, agregados = [], 0
    for clave, col, tipo, usa in PAG_INA:
        x = c.execute(f'SELECT fecha, "{col}" FROM serie WHERE "{col}" IS NOT NULL ORDER BY fecha DESC LIMIT 1').fetchone() \
            if col in columnas(c) else None
        base = (x[0], x[1]) if x else None
        rep, inf = fuentes.get("reporte", {}).get(col), fuentes.get("informe", {}).get(col)
        hoy = date.today().isoformat()
        rep = rep if rep and rep[0] <= hoy else None              # nunca fechas futuras
        inf = inf if inf and inf[0] <= hoy else None
        # OCR sin Reporte para comparar: solo se acepta si el cambio respecto de la base es plausible
        if inf and not (rep and rep[0] == inf[0]) and base and inf[0] > base[0]:
            dias = (date.fromisoformat(inf[0]) - date.fromisoformat(base[0])).days
            salto = abs(inf[1] - base[1]) > (min(0.15 + 0.35 * dias, 1.0) if tipo == "h" else 0.30 * max(base[1], 1))
            if salto:
                inf = (inf[0], inf[1], "dudoso")
        # OCR dudoso: si el informe y el reporte son del mismo día y no coinciden, se descarta el OCR
        if inf and rep and inf[0] == rep[0] and abs(inf[1] - rep[1]) > (0.02 if tipo == "h" else 0.02 * rep[1]):
            inf = (inf[0], inf[1], "dudoso")
        cand = [s for s in ((rep, "Reporte diario"), (inf, "Informe hidrométrico")) if s[0] and len(s[0]) == 2]
        nuevo = max(cand, key=lambda s: s[0][0]) if cand else None
        if nuevo and (not base or nuevo[0][0] > base[0]):
            guardar(c, col, {nuevo[0][0]: nuevo[0][1]})
            c.execute("INSERT OR REPLACE INTO origen VALUES (?,?,?,?)", (nuevo[0][0], col, nuevo[1], nuevo[0][1]))
            accion = f"agregado {nuevo[0][0]} desde {nuevo[1]}" if usa else f"guardado {nuevo[0][0]} (solo comparación)"
            agregados += usa
        elif nuevo and base and nuevo[0][0] == base[0]:
            dif = abs(nuevo[0][1] - base[1])
            lim = 0.05 if tipo == "h" else 0.03 * max(base[1], 1)
            accion = "al día, coincide" if dif <= lim else f"al día, difiere {dif:.2f} m" if tipo == "h" else f"al día, difiere {dif:,.0f} m³/s".replace(",", ".")
        elif nuevo:
            accion = "la base tiene un dato más nuevo"
        elif inf and len(inf) == 3:
            accion = "valor del Informe (OCR) descartado por dudoso"
        else:
            accion = "sin dato en las páginas"
        filas.append({"var": col, "tipo": tipo, "usa": usa, "base": base, "reporte": rep, "informe": inf, "accion": accion})
        log(f"   {col}: base {base[0] if base else '—'} · reporte {rep[0] if rep else '—'} · informe {inf[0] if inf else '—'} → {accion}")
    for f in filas:                                           # Itaipú: INA contra ONS del mismo día (o el último del ONS)
        if f["var"] == "Q_Itaipu_INA":
            dia = (f["reporte"] or f["informe"] or [None])[0]
            ons = (c.execute("SELECT fecha, Q_Itaipu_def FROM serie WHERE fecha=? AND Q_Itaipu_def IS NOT NULL", (dia,)).fetchone() if dia else None) \
                or c.execute("SELECT fecha, Q_Itaipu_def FROM serie WHERE Q_Itaipu_def IS NOT NULL ORDER BY fecha DESC LIMIT 1").fetchone()
            f["ons"] = (ons[0], ons[1]) if ons else None
    res = {"revisado": datetime.now().isoformat(timespec="seconds"), "informe_fecha": fecha_inf, "informe_nota": nota_inf,
           "reporte_ok": "reporte" in fuentes, "informe_valores": len(fuentes.get("informe") or {}), "agregados": agregados, "filas": filas}
    VERIF_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"   verificación INA: {agregados} dato(s) nuevo(s) agregado(s) a la base")
    return res


# ------------------------------------------------------------------ Prefectura Naval Argentina (fuente alternativa de alturas)
PNA_URL = "https://contenidosweb.prefecturanaval.gob.ar/alturas/"
PNA_JSON = DAT / "pna_ultimo.json"
# (texto del puerto en la página de PNA, columna de la base, se usa para completar la base)
PNA_PUERTOS = [("BARRANQUERAS", "H_Barranqueras", True), ("CORRIENTES", "H_Corrientes", True),
               ("FORMOSA", "H_Formosa", True), ("ITA IBATE", "H_ItaIbate", True), ("ITUZAINGO", "H_Ituzaingo", True),
               ("POSADAS", "H_Posadas", True), ("BERMEJO", "H_Bermejo", True), ("PILCOMAYO", "H_Pilcomayo", True),
               ("PASO DE LA PATRIA", "H_PasoPatria", False), ("ITATI", "H_Itati", False), ("EMPEDRADO", "H_Empedrado", False),
               ("BELLA VISTA", "H_BellaVista", False), ("GOYA", "H_Goya", False), ("RECONQUISTA", "H_Reconquista", False)]


def _pna_filas(txt):
    """Filas de las tablas de la página como listas de textos de celda."""
    import html as _html
    filas = []
    for tr in re.finditer(r"<tr\b.*?</tr>", txt, re.S | re.I):
        celdas = [_html.unescape(re.sub(r"<[^>]+>", " ", c)).strip()
                  for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", tr.group(0), re.S | re.I)]
        celdas = [" ".join(c.split()) for c in celdas]
        if celdas:
            filas.append(celdas)
    return filas


def leer_pna():
    """Tabla de alturas de PNA: {columna: (fecha, altura, puerto)}. Una sola consulta por actualización."""
    import urllib.robotparser
    rp = urllib.robotparser.RobotFileParser()
    try:
        rp.parse(bajar(PNA_URL.split("/alturas")[0] + "/robots.txt", timeout=20, intentos=1).decode("utf-8", "replace").splitlines())
        if not rp.can_fetch(UA["User-Agent"], PNA_URL):
            raise RuntimeError("robots.txt del sitio no permite la consulta automática")
    except RuntimeError as e:
        if "robots.txt del sitio" in str(e):
            raise
    txt = bajar(PNA_URL, timeout=60).decode("utf-8", errors="replace")
    filas, hoy, out = _pna_filas(txt), date.today().isoformat(), {}
    for celdas in filas:
        for clave, col, usa in PNA_PUERTOS:
            i = next((k for k, c in enumerate(celdas) if _norm(c) == clave or _norm(c).startswith(clave + " ")
                      or _norm(c).endswith(" " + clave)), None)
            if i is None or col in out:
                continue
            alt = next((num(c.replace(",", ".")) for c in celdas[i + 1:] if re.fullmatch(r"-?\d{1,2}[.,]\d{1,2}", c)), None)
            fm = next((re.search(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", c) for c in celdas[i + 1:]
                       if re.search(r"\d{1,2}/\d{1,2}/\d{2,4}", c)), None)
            if alt is None or not fm:
                continue
            d, m, y = fm.groups(); y = ("20" + y) if len(y) == 2 else y
            f = f"{int(y):04d}-{int(m):02d}-{int(d):02d}"
            if f <= hoy and -3 < alt < 12:
                out[col] = (f, alt, celdas[i])
    if not out:
        PNA_JSON.write_text(json.dumps({"revisado": datetime.now().isoformat(timespec="seconds"), "ok": False,
                                        "filas": len(filas), "muestra": [f for f in filas[:15]], "inicio_html": txt[:3000]},
                                       ensure_ascii=False, indent=1), encoding="utf-8")
        raise RuntimeError(f"no se encontraron los puertos en la página ({len(filas)} filas; ¿cambió el formato?)")
    return out


def completar_con_pna(c):
    """Fuente alternativa: si PNA trae una altura más nueva que la base (INA), la agrega con control de plausibilidad."""
    if os.environ.get("GITHUB_ACTIONS"):
        log("   PNA: no responde desde GitHub; sus alturas llegan desde la PC (datos/alturas_manuales.csv)")
        return {"ok": False, "error": "omitido en GitHub"}
    try:
        pna = leer_pna()
    except Exception as e:
        log(f"   PNA: no se pudo leer ({e})")
        return {"ok": False, "error": str(e)}
    c.execute("CREATE TABLE IF NOT EXISTS origen (fecha TEXT, columna TEXT, fuente TEXT, valor REAL, PRIMARY KEY (fecha, columna))")
    filas, agregados = [], 0
    for clave, col, usa in PNA_PUERTOS:
        if col not in pna:
            continue
        f, v, nombre = pna[col]
        if col not in columnas(c):
            c.execute(f'ALTER TABLE serie ADD COLUMN "{col}" REAL')
        x = c.execute(f'SELECT fecha, "{col}" FROM serie WHERE "{col}" IS NOT NULL ORDER BY fecha DESC LIMIT 1').fetchone()
        if x and f <= x[0]:
            dif = None
            if f == x[0]:
                dif = round(v - x[1], 2)
            accion = "al día" + (f", difiere {dif:+.2f} m" if dif and abs(dif) > 0.05 else ", coincide" if dif is not None else "")
        else:
            dias = (date.fromisoformat(f) - date.fromisoformat(x[0])).days if x else 0
            if x and abs(v - x[1]) > min(0.15 + 0.35 * dias, 1.0):
                accion = f"descartado por dudoso (salto {v - x[1]:+.2f} m en {dias} d)"
            else:
                guardar(c, col, {f: v})
                c.execute("INSERT OR REPLACE INTO origen VALUES (?,?,?,?)", (f, col, "PNA", v))
                accion = f"agregado {f} desde PNA" if usa else f"guardado {f} (puerto adicional)"
                agregados += usa
        filas.append({"var": col, "puerto": nombre, "pna": [f, v], "base": list(x) if x else None, "accion": accion})
        log(f"   PNA {nombre}: {v:.2f} m del {f} · base {x[0] if x else '—'} → {accion}".replace(".", ",", 1))
    PNA_JSON.write_text(json.dumps({"revisado": datetime.now().isoformat(timespec="seconds"), "ok": True,
                                    "agregados": agregados, "filas": filas}, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"   PNA: {len(pna)} puertos leídos, {agregados} dato(s) nuevo(s) agregado(s)")
    return {"ok": True, "puertos": len(pna), "agregados": agregados}


MANUAL_CSV = DAT / "alturas_manuales.csv"

def _valor_oficial(c, col, f):
    """Valor de la base para ese día si es oficial (INA/PNA); None si no hay o si vino de una carga manual o de
    copernicus.com.ar (esos se pueden reemplazar por una lectura más nueva)."""
    x = c.execute(f'SELECT "{col}" FROM serie WHERE fecha=?', (f,)).fetchone()
    if not x or x[0] is None:
        return None
    o = c.execute("SELECT fuente, valor FROM origen WHERE fecha=? AND columna=?", (f, col)).fetchone()
    no_oficial = o and (o[0].startswith("manual") or o[0].startswith("copernicus")) and abs(o[1] - x[0]) < 0.005
    return None if no_oficial else x[0]      # si el valor ya no es el cargado, lo reemplazó el dato oficial

def completar_manual(c):
    """Alturas cargadas a mano (por ejemplo, leídas en la página de Prefectura cuando el INA todavía no publicó).
    datos/alturas_manuales.csv: fecha,columna,altura,fuente,nota. Solo completan días que la base no tiene;
    si después llega el dato oficial para ese día, queda el oficial."""
    if not MANUAL_CSV.exists():
        return {"ok": True, "agregados": 0}
    import csv
    c.execute("CREATE TABLE IF NOT EXISTS origen (fecha TEXT, columna TEXT, fuente TEXT, valor REAL, PRIMARY KEY (fecha, columna))")
    agregados = 0
    for r in csv.DictReader(MANUAL_CSV.open(encoding="utf-8")):
        try:
            f, col, v = r["fecha"].strip(), r["columna"].strip(), float(r["altura"].replace(",", "."))
            date.fromisoformat(f)
        except Exception:
            continue
        if col not in columnas(c):
            continue
        x = _valor_oficial(c, col, f)
        if x is not None:
            log(f"   manual {col} {f}: {v:.2f} m · la base ya tiene {x:.2f} m (queda el dato oficial)")
            continue
        guardar(c, col, {f: v})
        c.execute("INSERT OR REPLACE INTO origen VALUES (?,?,?,?)", (f, col, "manual " + r.get("fuente", "").strip(), v))
        agregados += 1
        log(f"   manual {col} {f}: {v:.2f} m agregado ({r.get('fuente', '').strip()})")
    return {"ok": True, "agregados": agregados}


COPERNICUS_URL = "https://copernicus.com.ar/rio/barranqueras"
COPERNICUS_JSON = DAT / "copernicus.json"

def leer_copernicus(txt=None):
    """Altura de Barranqueras publicada en copernicus.com.ar (título tipo «… HOY — 7,63 m · actualizado 19/12»).
    Busca primero en el título y las metaetiquetas, después en el texto. Devuelve (fecha ISO, altura) o lanza un error."""
    import html as _html
    if txt is None:
        import urllib.robotparser
        rp = urllib.robotparser.RobotFileParser()
        try:
            rp.parse(bajar("https://copernicus.com.ar/robots.txt", timeout=20, intentos=1).decode("utf-8", "replace").splitlines())
            if not rp.can_fetch(UA["User-Agent"], COPERNICUS_URL):
                raise RuntimeError("robots.txt del sitio no permite la consulta automática")
        except RuntimeError as e:
            if "robots.txt del sitio" in str(e):
                raise
        txt = bajar(COPERNICUS_URL, timeout=40).decode("utf-8", errors="replace")
    partes = re.findall(r"<title[^>]*>(.*?)</title>", txt, re.S | re.I)
    partes += re.findall(r'<meta[^>]+(?:og:title|twitter:title|og:description|name="description")[^>]*content="([^"]+)"', txt, re.I)
    partes += re.findall(r'<meta[^>]+content="([^"]+)"[^>]*(?:og:title|og:description|name="description")', txt, re.I)
    cuerpo = re.sub(r"<script\b.*?</script>|<style\b.*?</style>", " ", txt, flags=re.S | re.I)
    partes.append(re.sub(r"<[^>]+>", " ", cuerpo))
    hoy = date.today()
    for t in partes:
        t = " ".join(_html.unescape(t).split())
        mv = re.search(r"(\d{1,2}[.,]\d{1,2})\s*m(?:etros)?\b", t)
        mf = (re.search(r"actualizad[oa]\s+(?:el\s+)?(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", t, re.I)
              or re.search(r"lectura\s+del?\s+(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", t, re.I))
        if not (mv and mf):
            continue
        d, m, y = mf.groups()
        con_anio = bool(y)
        y = int(("20" + y) if len(y) == 2 else y) if con_anio else hoy.year
        try:
            f = date(y, int(m), int(d))
            if not con_anio and f > hoy:
                f = date(y - 1, int(m), int(d))
        except ValueError:
            continue
        v = float(mv.group(1).replace(",", "."))
        if f <= hoy and -3 < v < 12:
            todo = " ".join(_html.unescape(partes[-1]).split()); vt = mv.group(1); mh = None
            for k in [m_.start() for m_ in re.finditer(re.escape(vt), todo)] + [None]:
                zona = todo[max(0, k - 200):k + 200] if k is not None else t + " " + todo[:3000]
                mh = re.search(r"(\d{1,2})[:.](\d{2})\s*(?:h|hs|horas)\b|(?:hora|a las)\s*(\d{1,2})[:.](\d{2})", zona, re.I)
                if mh: break
            if mh and not mh.group(1): mh = re.match(r"(\d{1,2}):(\d{2})", f"{mh.group(3)}:{mh.group(4)}")
            leer_copernicus.hora = f"{int(mh.group(1)):02d}:{mh.group(2)}" if mh and int(mh.group(1)) < 24 else None
            return f.isoformat(), v
    raise RuntimeError("no se encontró la altura con su fecha en la página (¿cambió el formato?)")


def completar_copernicus(c):
    """Fuente alternativa para Barranqueras: copernicus.com.ar. Igual que las alturas manuales, solo completa días
    que la base todavía no tiene (si después llega el dato oficial del INA para ese día, queda el oficial) y descarta
    saltos poco creíbles respecto del último dato."""
    col = "H_Barranqueras"
    try:
        f, v = leer_copernicus()
    except Exception as e:
        log(f"   copernicus.com.ar: no se pudo leer ({e})")
        COPERNICUS_JSON.write_text(json.dumps({"revisado": datetime.now().isoformat(timespec="seconds"), "ok": False,
                                               "error": str(e)}, ensure_ascii=False, indent=1), encoding="utf-8")
        return {"ok": False, "error": str(e)}
    c.execute("CREATE TABLE IF NOT EXISTS origen (fecha TEXT, columna TEXT, fuente TEXT, valor REAL, PRIMARY KEY (fecha, columna))")
    guardar_lectura(c, f, getattr(leer_copernicus, "hora", None), col, v, "copernicus")
    log(f"   copernicus.com.ar: hora de la lectura {getattr(leer_copernicus, 'hora', None) or 'no indicada en la página'}")
    x = _valor_oficial(c, col, f)
    u = c.execute(f'SELECT fecha, "{col}" FROM serie WHERE "{col}" IS NOT NULL AND fecha<? ORDER BY fecha DESC LIMIT 1', (f,)).fetchone()
    if x is not None:
        accion = f"la base ya tiene el dato oficial ({x:.2f} m) para ese día"
    elif u and abs(v - u[1]) > min(0.15 + 0.35 * (date.fromisoformat(f) - date.fromisoformat(u[0])).days, 1.0):
        accion = f"descartado por dudoso (salto {v - u[1]:+.2f} m desde el {u[0]})"
    else:
        guardar(c, col, {f: v})
        c.execute("INSERT OR REPLACE INTO origen VALUES (?,?,?,?)", (f, col, "copernicus.com.ar", v))
        accion = "agregado"
    log(f"   copernicus.com.ar Barranqueras: {v:.2f} m del {f} → {accion}")
    COPERNICUS_JSON.write_text(json.dumps({"revisado": datetime.now().isoformat(timespec="seconds"), "ok": True,
                                           "fecha": f, "altura": v, "accion": accion}, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True, "fecha": f, "altura": v, "accion": accion}


def actualizar(con_ml=True):
    with LOCK:
        if ESTADO["estado"] == "corriendo":
            return False
        ESTADO.update(estado="corriendo", paso="", avance=0, log=[], inicio=datetime.now().isoformat(timespec="seconds"),
                      fin=None, resumen=None)
    ok, resumen = True, {}
    try:
        hoy = date.today()
        with conectar() as c:
            antes = ultima_fecha(c, "H_Barranqueras")
            paso("1/7 Alturas y caudales INA/PNA", 5)
            resumen["ina"] = descargar_ina(c, hoy); c.commit()
            try:
                resumen["red"] = descargar_red(c, hoy); c.commit()
            except Exception as e:
                log(f"   red de escalas: error {e}")
            paso("2/7 Caudales de Itaipú e Iguazú (ONS)", 50)
            resumen["ons"] = descargar_ons(c, hoy); c.commit()
            paso("3/7 Reporte diario, Informe hidrométrico del INA y alturas de Prefectura", 62)
            try:
                resumen["paginas_ina"] = {k: v for k, v in verificar_paginas_ina(c).items() if k != "filas"}; c.commit()
            except Exception as e:
                log(f"   verificación con las páginas del INA: no se pudo completar ({e})")
            for k, fn, nom in (("pna", completar_con_pna, "PNA"), ("manual", completar_manual, "alturas manuales"),
                               ("copernicus", completar_copernicus, "copernicus.com.ar")):
                try:                                   # cada fuente por separado: si una falla, las otras siguen
                    resumen[k] = fn(c); c.commit()
                except Exception as e:
                    log(f"   {nom}: no se pudo completar ({e})")
            paso("4/7 Pronóstico oficial del INA", 70)
            try:
                resumen["ina_pronostico"] = descargar_pronostico_ina(c); c.commit()
            except Exception as e:
                log(f"   pronóstico oficial INA: no se pudo descargar ({e})")
            try:
                resumen["tabprono"] = descargar_tabprono(c); c.commit()
            except Exception as e:
                log(f"   TabProno del INA: no se pudo leer ({e})")
            paso("5/7 Guardando base y CSV", 75)
            exportar_csv(c)
            despues = ultima_fecha(c, "H_Barranqueras")
            resumen["altura"] = {"antes": antes, "despues": despues}
            log(f"   altura de Barranqueras: última {despues} (antes {antes})")
        try:
            aa = alerta_aguas_arriba(datos_api())
            resumen["alerta_aa"] = aa and {"estado": aa["estado"], "dias_alerta": aa["peor"]["dias_alerta"],
                                           "dias_evacuacion": aa["peor"]["dias_evacuacion"]}
            if aa:
                ALERTA_JSON.write_text(json.dumps(aa, ensure_ascii=False, indent=1), encoding="utf-8")
            log("   " + texto_alerta(aa))
        except Exception as ex:
            log(f"   alerta aguas arriba: no se pudo calcular ({ex})")
        paso("6/7 Pronóstico de machine learning", 78)
        resumen["ml"] = correr_ml() if con_ml else "omitido"
        paso("7/7 Historial de pronósticos y Excel", 94)
        try:
            n = guardar_pronosticos()
            rec = reconstruir_pronosticos()
            log(f"   pronósticos guardados: {n} valores" + (f"; {rec} día(s) anteriores reconstruidos" if rec else ""))
            resumen["excel"] = generar_excel_pronosticos()
            log("   Excel: " + resumen["excel"])
        except Exception as ex:
            resumen["excel"] = f"ERROR: {ex}"; log(f"   Excel de pronósticos: no se pudo generar ({ex})")
        errores = [k for k, v in resumen["ina"].items() if str(v).startswith("ERROR")]
        pag = resumen.get("paginas_ina") or {}
        if len(errores) == len(SERIES_INA) and not (pag.get("reporte_ok") or pag.get("informe_valores")):
            ok = False; log("No se pudo descargar ningún dato del INA. ¿Hay conexión a internet?")
        elif len(errores) == len(SERIES_INA):
            log("La API del INA no respondió; se usaron los datos del Reporte diario / Informe hidrométrico.")
    except Exception as e:
        ok = False; log("ERROR: " + str(e)); traceback.print_exc()
    with conectar() as c:
        c.execute("INSERT INTO actualizaciones (inicio, fin, ok, ultima_altura, detalle) VALUES (?,?,?,?,?)",
                  (ESTADO["inicio"], datetime.now().isoformat(timespec="seconds"), int(ok),
                   (resumen.get("altura") or {}).get("despues"), json.dumps(resumen, ensure_ascii=False)))
    with LOCK:
        ESTADO.update(estado="ok" if ok else "error", avance=100, fin=datetime.now().isoformat(timespec="seconds"),
                      resumen=resumen, paso="Listo" if ok else "Terminó con errores")
    log("Actualización terminada" if ok else "Actualización con errores")
    return True


# ------------------------------------------------------------------ datos para el simulador
def completar(v, adelante=True):
    """interpola huecos internos; repite el último valor hacia adelante y el primero hacia atrás."""
    v = list(v); idx = [i for i, x in enumerate(v) if x is not None]
    if not idx:
        return v
    for a, b in zip(idx, idx[1:]):
        for i in range(a + 1, b):
            v[i] = v[a] + (v[b] - v[a]) * (i - a) / (b - a)
    for i in range(idx[0]):
        v[i] = v[idx[0]]
    if adelante:
        for i in range(idx[-1] + 1, len(v)):
            v[i] = v[idx[-1]]
    return v



def percentil_epoca(c, col, fecha, valor, ventana=15):
    """Ubica 'valor' dentro de los caudales históricos de la misma época del año (±ventana días, años anteriores al
    de 'fecha'). Devuelve {"p90", "pct", "alto", "n", "anios"} o None si hay pocos datos."""
    d = date.fromisoformat(fecha)
    doy = d.timetuple().tm_yday
    vals = []
    for f, v in c.execute(f'SELECT fecha, "{col}" FROM serie WHERE "{col}" IS NOT NULL AND "{col}">0 AND fecha<?',
                          (f"{d.year}-01-01",)):
        dd = abs(date.fromisoformat(f).timetuple().tm_yday - doy)
        if min(dd, 366 - dd) <= ventana:
            vals.append(v)
    if len(vals) < 200:
        return None
    vals.sort()
    p90 = vals[int(0.9 * (len(vals) - 1))]
    pct = 100 * sum(1 for x in vals if x <= valor) / len(vals)
    anios = c.execute(f'SELECT MIN(fecha) FROM serie WHERE "{col}" IS NOT NULL').fetchone()[0][:4]
    return {"p90": round(p90, 2), "max": round(vals[-1], 2), "pct": round(pct), "alto": valor >= p90, "n": len(vals),
            "anios": f"{anios}–{d.year - 1}"}


def datos_api(hasta=None):
    """Datos para el simulador. Con 'hasta' devuelve los datos tal como estaban ese día (para reconstruir pronósticos)."""
    k = json.load(open(PARAM, encoding="utf-8")).get("k_SaltoCaxias_a_Andresito", 1.13) if PARAM.exists() else 1.13
    with conectar() as c:
        t0 = ultima_fecha(c, "H_Barranqueras")
        if hasta and hasta < t0:
            t0 = c.execute("SELECT MAX(fecha) FROM serie WHERE H_Barranqueras IS NOT NULL AND fecha<=?", (hasta,)).fetchone()[0]
        desde = (date.fromisoformat(t0) - timedelta(days=DIAS_API)).isoformat()
        senales = []
        for col, nom, rama, lag in SENALES:
            if col in columnas(c):
                x = c.execute(f'SELECT fecha, "{col}" FROM serie WHERE "{col}" IS NOT NULL AND "{col}">0 ORDER BY fecha DESC LIMIT 1').fetchone()
                if x:
                    sx = {"n": nom, "rama": rama, "v": round(x[1], 2), "f": x[0], "lag": lag}
                    try:
                        ep = percentil_epoca(c, col, x[0], x[1])
                        if ep:
                            sx["epoca"] = ep
                    except Exception as e:
                        log(f"   percentil de la época {col}: {e}")
                    senales.append(sx)
        extra = "".join(f', "{x}"' if x in columnas(c) else f', NULL AS "{x}"' for x in AGUAS_ARRIBA.values())
        filas = c.execute("SELECT fecha, H_Barranqueras, Q_Itaipu_def, Q_Andresito, Q_SaltoCaxias_def, Q_Pilcomayo, Q_Yacyreta_ef"
                          + extra + " FROM serie WHERE fecha>=? AND fecha<=? ORDER BY fecha", (desde, t0)).fetchall()
        ina_emi = c.execute("SELECT MAX(emision) FROM pronostico_ina WHERE estacion='Barranqueras'").fetchone()[0]
        ina = c.execute("SELECT fecha, inferior, medio, superior FROM pronostico_ina WHERE estacion='Barranqueras' "
                        "AND emision=? AND fecha>? ORDER BY fecha", (ina_emi, t0)).fetchall() if ina_emi else []
        act = c.execute("SELECT fin, ok FROM actualizaciones ORDER BY id DESC LIMIT 1").fetchone()
        qmax = {}                                          # máximo diario de toda la base para cada caudal
        for kq, cq in (("QY", "Q_Yacyreta_ef"), ("QP", "Q_Pilcomayo"), ("QI", "Q_Itaipu_def"), ("QG", "Q_Andresito")):
            if cq in columnas(c):
                x = c.execute(f'SELECT fecha, "{cq}" FROM serie WHERE "{cq}" IS NOT NULL AND fecha<=? ORDER BY "{cq}" DESC LIMIT 1', (t0,)).fetchone()
                d0 = c.execute(f'SELECT MIN(fecha) FROM serie WHERE "{cq}" IS NOT NULL').fetchone()[0]
                if x:
                    qmax[kq] = {"v": round(x[1]), "f": x[0], "desde": d0}
        red = None
        if not hasta:
            try:
                red = transito_onda(c)
            except Exception as e:
                log(f"   tránsito de la onda: {e}")
    verif = None
    if VERIF_JSON.exists():
        try:
            verif = json.loads(VERIF_JSON.read_text(encoding="utf-8"))
        except Exception:
            pass
    # serie diaria continua
    d0, d1 = date.fromisoformat(filas[0]["fecha"]), date.fromisoformat(t0)
    dias = [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]
    m = {r["fecha"]: r for r in filas}
    col = lambda n: [m[f][n] if f in m else None for f in dias]
    H, QI, QA, QS, QP = col("H_Barranqueras"), col("Q_Itaipu_def"), col("Q_Andresito"), col("Q_SaltoCaxias_def"), col("Q_Pilcomayo")
    QY = col("Q_Yacyreta_ef")
    QG = [QA[i] if QA[i] is not None else (k * QS[i - 1] if i > 0 and QS[i - 1] is not None else None) for i in range(len(dias))]
    ultimo = lambda v: next((dias[i] for i in range(len(v) - 1, -1, -1) if v[i] is not None), None)
    obs = {"QI": ultimo(QI), "QG": ultimo(QG), "QP": ultimo(QP), "QY": ultimo(QY)}
    QI, QG, QP = completar(QI), completar(QG), completar(QP)
    r = lambda v, n=1: [None if x is None else round(x, n) for x in v]
    n = DIAS_API
    # pronóstico ML vigente (solo si se emitió con la misma última altura)
    ml, ml_emi = [], None
    if ML_JSON.exists():
        try:
            j = json.load(open(ML_JSON, encoding="utf-8")); ml_emi = j.get("emision")
            if ml_emi == t0:
                ml = [{"f": p["fecha"], "m": round(p["H_pronostico_m"], 2), "lo": round(p["banda90_inf_m"], 2),
                       "hi": round(p["banda90_sup_m"], 2)} for p in j["pronostico"]]
        except Exception:
            pass
    nn, arb = [], []
    if ML2_JSON.exists():
        try:
            j = json.load(open(ML2_JSON, encoding="utf-8"))
            if j.get("emision") == t0:
                nn = [{"f": p["fecha"], "m": round(p["H_neural_m"], 2), "lo": round(p["neural_inf_m"], 2), "hi": round(p["neural_sup_m"], 2)}
                      for p in j["pronostico"]]
                arb = [{"f": p["fecha"], "m": round(p["H_arboles_m"], 2), "lo": round(p["arboles_inf_m"], 2), "hi": round(p["arboles_sup_m"], 2)}
                       for p in j["pronostico"]]
        except Exception:
            pass
    fam, prom = {}, []
    if ML3_JSON.exists():
        try:
            j = json.load(open(ML3_JSON, encoding="utf-8"))
            if j.get("emision") == t0:
                fam = {k: [{"f": p["fecha"], "m": round(p["m"], 2), "lo": round(p["lo"], 2), "hi": round(p["hi"], 2)} for p in v]
                       for k, v in j["modelos"].items() if v}
                todos = dict(fam); todos.update({"LightGBM": ml, "Neural": nn, "Arboles": arb})
                todos = {k: v for k, v in todos.items() if v}
                fam.update({"LightGBM": ml, "Neural": nn, "Arboles": arb})
                eq = j.get("errores_promedio", {})
                for h, fch in enumerate(sorted({p["f"] for v in todos.values() for p in v}), start=1):
                    vals = [p["m"] for v in todos.values() for p in v if p["f"] == fch]
                    if len(vals) >= 3:
                        mp = sum(vals) / len(vals); q = eq.get(str(h), [-0.1, 0.1])
                        prom.append({"f": fch, "m": round(mp, 2), "lo": round(mp + min(q[0], -0.02), 2), "hi": round(mp + max(q[1], 0.02), 2),
                                     "n": len(vals)})
        except Exception as e:
            log(f"   familias ML: {e}")
    out = {
        "ok": True, "t0": t0, "D": {"fechas": dias[-n:], "QI": r(QI[-n:], 0), "QG": r(QG[-n:], 0), "QP": r(QP[-n:], 0), "H": r(H[-n:], 2), "QY": r(QY[-n:], 0),
              **{k: r(col(c)[-n:], 0) for k, c in AGUAS_ARRIBA.items()}, "QMAX": qmax},
        "senales": senales, "red": red,
        "obs_hasta": obs, "ML": ml, "ml_emision": ml_emi, "NN": nn, "ARB": arb, "FAM": fam, "PROM": prom, "ml_disponible": ML_SCRIPT.exists(),
        "INA": [{"f": x["fecha"], "m": x["medio"], "lo": x["inferior"] if x["inferior"] is not None else x["medio"],
                 "hi": x["superior"] if x["superior"] is not None else x["medio"]} for x in ina if x["medio"] is not None],
        "ina_emision": ina_emi, "actualizado": act["fin"] if act else None, "actualizado_ok": bool(act["ok"]) if act else None,
        "verif_ina": verif,
    }
    try:
        out["alerta_aa"] = alerta_aguas_arriba(out)
    except Exception as ex:
        out["alerta_aa"] = None; print("alerta aguas arriba:", ex)
    return out


# ------------------------------------------------------------------ HTTP
class Manejador(BaseHTTPRequestHandler):
    server_version = "Barranqueras/1.0"

    def log_message(self, fmt, *args):            # silencio salvo errores
        if args and str(args[1])[:1] in "45":
            sys.stderr.write("%s  %s\n" % (self.address_string(), fmt % args))

    def enviar(self, cuerpo, tipo="application/json; charset=utf-8", codigo=200, extra=None):
        if isinstance(cuerpo, (dict, list)):
            cuerpo = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self):
        ruta = self.path.split("?")[0]
        try:
            if ruta in ("/", "/index.html"):
                self.enviar(INDEX.read_bytes(), "text/html; charset=utf-8")
            elif ruta == "/api/data":
                self.enviar(datos_api())
            elif ruta == "/api/ping":
                self.enviar({"ok": True, "app": "simulador-barranqueras"})
            elif ruta == "/api/estado":
                with LOCK:
                    self.enviar(dict(ESTADO))
            elif ruta == "/descargas/serie_integrada.csv":
                self.enviar(CSV_SERIE.read_bytes(), "text/csv; charset=utf-8",
                            extra={"Content-Disposition": f'attachment; filename="{CSV_SERIE.name}"'})
            elif ruta == "/descargas/pronosticos.xlsx":
                if not EXCEL_PRON.exists():
                    generar_excel_pronosticos()
                self.enviar(EXCEL_PRON.read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            extra={"Content-Disposition": f'attachment; filename="{EXCEL_PRON.name}"'})
            elif ruta == "/favicon.ico":
                self.enviar(b"", "image/x-icon", 204)
            else:
                self.enviar({"ok": False, "error": "no existe"}, codigo=404)
        except Exception as e:
            traceback.print_exc()
            self.enviar({"ok": False, "error": str(e)}, codigo=500)

    def do_POST(self):
        p = self.server.server_address[1]
        origen = self.headers.get("Origin")
        if origen and origen.rstrip("/") not in (f"http://127.0.0.1:{p}", f"http://localhost:{p}", f"http://[::1]:{p}"):
            self.enviar({"ok": False, "error": "origen no permitido"}, codigo=403); return
        if self.path.split("?")[0] == "/api/actualizar":
            con_ml = "sin_ml" not in self.path
            with LOCK:
                corriendo = ESTADO["estado"] == "corriendo"
            if not corriendo:
                threading.Thread(target=actualizar, args=(con_ml,), daemon=True).start()
                time.sleep(0.2)
            with LOCK:
                self.enviar({"ok": True, "ya_corriendo": corriendo, "estado": dict(ESTADO)}, codigo=202)
        else:
            self.enviar({"ok": False, "error": "no existe"}, codigo=404)


class Servidor(ThreadingHTTPServer):
    """No comparte el puerto con otra aplicación (en Windows SO_REUSEADDR permite 'robar' un puerto ocupado)."""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()



# ------------------------------------------------------------------ alerta temprana aguas arriba
# Misma lógica que alertaAA() de los simuladores y la app: corre M5 con los caudales medidos del día
# (Itaipú, Iguazú, Paraguay) mantenidos constantes, con las dos calibraciones, y se queda con la más desfavorable.
PARAM_M5 = BASE / "cascada" / "resultados" / "parametros_M5_simulador.json"
PARAM_M5N = BASE / "el_nino" / "resultados" / "parametros_M5_El_Nino.json"
ALERTA_JSON = DAT / "alerta_aguas_arriba.json"
LV_ALERTA, LV_EVAC = 6.0, 6.5
NIVELES_AA = ["normal", "vigilancia", "alerta", "evacuacion"]
VIAJE_AA = {"El Niño": (6.3, 17.4), "general": (5.4, 13.4)}   # Itaipú → Barranqueras, 50 % y 95 % del efecto


def _sim_m5_constante(P, D, cur, HZ=30):
    """Réplica de simulate() del simulador con los caudales de hoy sostenidos."""
    import math
    cf = lambda K: (0.5 / (K + 0.5), (K - 0.5) / (K + 0.5))
    QI, QG, QP = list(D["QI"]), list(D["QG"]), list(D["QP"])
    t0 = len(D["fechas"]) - 1
    QI[t0] = cur["it"]
    QI += [cur["it"]] * HZ; QG += [cur["ig"]] * HZ; QP += [cur["py"]] * HZ
    T, n1, n2, Lg = len(QI), P["n1"], P["n2"], P["lags"]
    a1, b1 = cf(n2["K1"]); a2, b2 = cf(n2["K2"])
    I1 = lambda t: QI[max(0, t - Lg["Itaipu"])]; I2 = lambda t: QG[max(0, t - Lg["Iguazu"])]
    O1, O2 = [I1(0)], [I2(0)]
    for t in range(1, T):
        O1.append(a1 * I1(t) + a1 * I1(t - 1) + b1 * O1[-1]); O2.append(a2 * I2(t) + a2 * I2(t - 1) + b2 * O2[-1])
    Yh = [O1[t] + n2["lam"] * O2[t] + n2["q"] for t in range(T)]
    QYo = D.get("QY") or []
    iy = next((t for t in range(min(t0, len(QYo) - 1), -1, -1) if QYo[t] is not None), -1)
    yoff = QYo[iy] - Yh[iy] if iy >= 0 else 0.0
    QY = [QYo[t] if (t <= iy and QYo[t] is not None) else Yh[t] + yoff for t in range(T)]
    a3, b3 = cf(n1["K"]); I3 = lambda t: QY[max(0, t - Lg["Yacyreta"])]
    O3 = [I3(0)]
    for t in range(1, T):
        O3.append(a3 * I3(t) + a3 * I3(t - 1) + b3 * O3[-1])
    hq = lambda qt, qp: n1["a"] + n1["b"] * math.log(max(qt, 1000) / 1e4) + n1["c"] * qp / max(qt, 1000)
    H = [hq(O3[t] + n1["mu"] * QP[t] + n1["q0"], QP[t]) for t in range(T)]
    corr = D["H"][t0] - H[t0]
    Hs, lo, hi = [], [], []
    for k in range(1, HZ + 1):
        h, j = H[t0 + k] + corr, min(k, len(P["BP05"])) - 1
        Hs.append(h); lo.append(h + P["BP05"][j]); hi.append(h + P["BP95"][j])
    eq = cur["it"] + n2["lam"] * cur["ig"] + n2["q"] + yoff + n1["mu"] * cur["py"] + n1["q0"]
    return {"Hs": Hs, "lo": lo, "hi": hi, "corr": corr, "eqQt": eq, "Heq": hq(eq, cur["py"]) + corr, "yoff": yoff}


def alerta_aguas_arriba(api):
    """Nivel 0 normal · 1 vigilancia · 2 alerta (6,00 m) · 3 evacuación (6,50 m) y días estimados de llegada."""
    import math
    D = api["D"]; f = D["fechas"]; t0 = len(f) - 1
    oq = (api.get("obs_hasta") or {}).get("QI")
    iq = f.index(oq) if oq in f else t0
    cur = {"it": D["QI"][iq], "ig": D["QG"][t0], "py": D["QP"][t0]}
    todas = []
    for nom, ruta in (("El Niño", PARAM_M5N), ("general", PARAM_M5)):
        if not ruta.exists():
            continue
        P = json.loads(ruta.read_text(encoding="utf-8")); n1, n2 = P["n1"], P["n2"]
        r = _sim_m5_constante(P, D, cur)
        qde = lambda h: 1e4 * math.exp((h - r["corr"] - n1["a"]) / n1["b"])
        py = n1["mu"] * cur["py"] + n1["q0"]
        pri = lambda a, u: next((k + 1 for k, v in enumerate(a) if v >= u), None)
        pk = max(r["Hs"])
        x = {"calibracion": nom, "H_equilibrio": round(r["Heq"], 2), "Qt_equilibrio": round(r["eqQt"]),
             "itaipu_mas_iguazu": round(cur["it"] + n2["lam"] * cur["ig"] + n2["q"] + r["yoff"]),
             "umbral_alerta": round(qde(LV_ALERTA) - py), "umbral_evacuacion": round(qde(LV_EVAC) - py),
             "dias_alerta": pri(r["Hs"], LV_ALERTA), "dias_alerta_banda": [pri(r["hi"], LV_ALERTA), pri(r["lo"], LV_ALERTA)],
             "dias_evacuacion": pri(r["Hs"], LV_EVAC), "dias_evacuacion_banda": [pri(r["hi"], LV_EVAC), pri(r["lo"], LV_EVAC)],
             "pico": round(pk, 2), "dias_pico": r["Hs"].index(pk) + 1, "dias_estabiliza": pri(r["Hs"], pk - 0.05)}
        dmin = x["dias_alerta_banda"][0]
        cb = cur["it"] + n2["lam"] * cur["ig"] + n2["q"]          # combinado sin el ajuste a Yacyretá medido
        x["itaipu_mas_iguazu_sin_ajuste"] = round(cb)
        x["nivel_modelo"] = (3 if (r["Heq"] >= LV_EVAC or x["dias_evacuacion"]) else
                             2 if (r["Heq"] >= LV_ALERTA or x["dias_alerta"]) else
                             1 if (r["Heq"] >= LV_ALERTA - 0.5 or x["itaipu_mas_iguazu"] >= 0.9 * x["umbral_alerta"] or (dmin and dmin <= 7)) else 0)
        ca, ce = qde(LV_ALERTA) - py, qde(LV_EVAC) - py
        x["nivel_caudales"] = 3 if cb >= ce else 2 if cb >= ca else 1 if cb >= 0.9 * ca else 0
        x["nivel"] = max(x["nivel_modelo"], x["nivel_caudales"])
        x["viaje_itaipu_dias"] = VIAJE_AA[nom]
        todas.append(x)
    if not todas:
        return None
    peor = todas[0]
    for x in todas[1:]:
        if x["nivel"] > peor["nivel"] or (x["nivel"] == peor["nivel"] and (x["dias_alerta"] or 99) < (peor["dias_alerta"] or 99)):
            peor = x
    return {"fecha": f[t0], "nivel": peor["nivel"], "estado": NIVELES_AA[peor["nivel"]],
            "caudales": {"itaipu": round(cur["it"]), "iguazu": round(cur["ig"]), "paraguay": round(cur["py"])},
            "peor": peor, "calibraciones": todas}


# ------------------------------------------------------------------ historial de pronósticos y Excel
EXCEL_PRON = BASE / "pronosticos" / "Pronosticos_Barranqueras.xlsx"
HZ_PRON = 14


def pronostico_m5(api, HZ=HZ_PRON):
    """Pronóstico M5 con los caudales del día sostenidos (lo mismo que muestra el simulador sin tocar los controles)."""
    D = api["D"]; f = D["fechas"]; t0 = len(f) - 1
    oq = (api.get("obs_hasta") or {}).get("QI")
    iq = f.index(oq) if oq in f else t0
    cur = {"it": D["QI"][iq], "ig": D["QG"][t0], "py": D["QP"][t0]}
    out = {}
    for nom, ruta in (("M5 El Niño", PARAM_M5N), ("M5 general", PARAM_M5)):
        if ruta.exists():
            r = _sim_m5_constante(json.loads(ruta.read_text(encoding="utf-8")), D, cur)
            out[nom] = [((date.fromisoformat(f[t0]) + timedelta(days=k + 1)).isoformat(), k + 1, r["Hs"][k], r["lo"][k], r["hi"][k])
                        for k in range(HZ)]
    return out


def guardar_pronosticos(api=None, origen="emitido"):
    """Guarda en la base los pronósticos del día (M5 con las dos calibraciones y machine learning)."""
    api = api or datos_api()
    e, ahora = api["t0"], datetime.now().isoformat(timespec="seconds")
    filas = [(e, met, fe, h, m, lo, hi, origen, ahora) for met, serie in pronostico_m5(api).items() for fe, h, m, lo, hi in serie]
    if origen == "emitido" and ML_JSON.exists():
        try:
            j = json.loads(ML_JSON.read_text(encoding="utf-8"))
            if j.get("emision") == e:
                filas += [(e, "ML", p["fecha"], p["horizonte_dias"], p["H_pronostico_m"], p.get("banda90_inf_m"),
                           p.get("banda90_sup_m"), origen, ahora) for p in j["pronostico"] if p["horizonte_dias"] <= HZ_PRON]
        except Exception as ex:
            log(f"   pronóstico ML no guardado ({ex})")
    with conectar() as c:
        modo = "REPLACE" if origen == "emitido" else "IGNORE"
        c.executemany(f"INSERT OR {modo} INTO pronosticos_emitidos VALUES (?,?,?,?,?,?,?,?,?)", filas)
    return len(filas)


def reconstruir_pronosticos(dias=30):
    """Completa los pronósticos M5 de los últimos días que no se guardaron, usando solo los datos de cada día."""
    with conectar() as c:
        t0 = ultima_fecha(c, "H_Barranqueras")
        desde = (date.fromisoformat(t0) - timedelta(days=dias)).isoformat()
        fechas = [r[0] for r in c.execute("SELECT fecha FROM serie WHERE H_Barranqueras IS NOT NULL AND fecha>=? AND fecha<?"
                                          " ORDER BY fecha", (desde, t0))]
        hechas = {r[0] for r in c.execute("SELECT DISTINCT emision FROM pronosticos_emitidos WHERE metodo LIKE 'M5%'")}
    n = 0
    for e in fechas:
        if e not in hechas:
            guardar_pronosticos(datos_api(hasta=e), origen="reconstruido"); n += 1
    return n


def generar_excel_pronosticos(destino=None):
    try:
        import excel_pronosticos as XP
    except ImportError as ex:
        return f"no se generó: falta openpyxl ({ex}). Instalar con:  py -m pip install openpyxl"
    destino = Path(destino) if destino else EXCEL_PRON
    destino.parent.mkdir(parents=True, exist_ok=True)
    try:
        aa = json.loads(ALERTA_JSON.read_text(encoding="utf-8")) if ALERTA_JSON.exists() else None
        txt = texto_alerta(aa) if aa else ""
    except Exception:
        txt = ""
    with conectar() as c:
        try:
            res = XP.generar(c, destino, txt)
        except PermissionError:
            alt = destino.with_name(f"{destino.stem}_{datetime.now():%Y%m%d_%H%M}{destino.suffix}")
            res = XP.generar(c, alt, txt) + f" (el archivo principal estaba abierto en Excel; se guardó como {alt.name})"
            destino = alt
    return f"{destino.relative_to(BASE) if destino.is_relative_to(BASE) else destino}: {res}"


def texto_alerta(a):
    if not a:
        return "Alerta aguas arriba: sin parámetros M5."
    p, q = a["peor"], a["caudales"]
    m = lambda v: f"{v:,}".replace(",", ".")
    base = (f"Itaipú {m(q['itaipu'])} · Iguazú {m(q['iguazu'])} · Paraguay {m(q['paraguay'])} m³/s; "
            f"Itaipú+Iguazú {m(p['itaipu_mas_iguazu_sin_ajuste'])} (ajustado a Yacyretá {m(p['itaipu_mas_iguazu'])}; umbral alerta {m(p['umbral_alerta'])}, evacuación {m(p['umbral_evacuacion'])})")
    if a["nivel"] >= 2 and p["nivel_modelo"] < a["nivel"]:
        cual = "EVACUACIÓN" if a["nivel"] == 3 else "ALERTA"
        v50, v95 = (str(v).replace(".", ",") for v in p["viaje_itaipu_dias"])
        return (f"*** {cual} por caudales aguas arriba: Itaipú+Iguazú {m(p['itaipu_mas_iguazu_sin_ajuste'])} supera el umbral; "
                f"Yacyretá medido todavía no acompaña. Llegada a Barranqueras: 50 % en ~{v50} días, 95 % en ~{v95} días. {base}")
    if a["nivel"] >= 2:
        d = p["dias_evacuacion"] if a["nivel"] == 3 else p["dias_alerta"]
        cual = "EVACUACIÓN (6,50 m)" if a["nivel"] == 3 else "ALERTA (6,00 m)"
        cuando = f"en {d} días" if d else "en más de 30 días"
        pico = f"{p['pico']:.2f}".replace(".", ",")
        return f"*** {cual} para Barranqueras {cuando}; pico {pico} m (calibración {p['calibracion']}). {base}"
    nom = "Vigilancia aguas arriba" if a["nivel"] == 1 else "Aguas arriba sin señal de alerta"
    return f"{nom}: equilibrio {str(p['H_equilibrio']).replace('.', ',')} m. {base}"


def puerto_ocupado(p):
    """True si ya hay algo escuchando en ese puerto (IPv4 o IPv6), aunque sea en otra dirección."""
    for fam, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(fam, socket.SOCK_STREAM) as k:
                k.settimeout(0.4)
                if k.connect_ex((host, p)) == 0:
                    return True
        except OSError:
            pass
    return False


def es_simulador(p):
    """True si en ese puerto ya está corriendo este mismo simulador."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{p}/api/ping", timeout=2) as r:
            return json.loads(r.read()).get("app") == "simulador-barranqueras"
    except Exception:
        return False


# ------------------------------------------------------------------ puente PC → GitHub para Prefectura
GH_REPO = os.environ.get("BARRANQUERAS_REPO", "sergio-v69/Altura_Barranqueras-")
CLAVE_GH = AQUI / "clave_github.txt"          # no se sube a GitHub (.gitignore)

def pna_a_github():
    """La página de Prefectura no responde desde los servidores de GitHub (bloquea conexiones del exterior), pero sí
    desde la PC. Esto lee Prefectura en la PC y agrega las alturas nuevas a datos/alturas_manuales.csv del repositorio
    por la API de GitHub; la revisión de cada 2 horas en GitHub las ve y actualiza la app.
    Necesita servidor/clave_github.txt con una clave fine-grained solo para el repositorio, permiso «Contents: Read and write»."""
    import base64
    tok = os.environ.get("GITHUB_TOKEN") or (CLAVE_GH.read_text(encoding="utf-8").strip().split()[0] if CLAVE_GH.exists() else "")
    if not tok:
        print(f"Falta la clave de GitHub en {CLAVE_GH}"); return 2
    pna = leer_pna()
    api = f"https://api.github.com/repos/{GH_REPO}/contents/datos/alturas_manuales.csv"
    hdr = {"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json", "User-Agent": "barranqueras-pc"}
    def pedir(metodo="GET", cuerpo=None):
        req = urllib.request.Request(api, data=json.dumps(cuerpo).encode() if cuerpo else None, method=metodo,
                                     headers={**hdr, **({"Content-Type": "application/json"} if cuerpo else {})})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    try:
        actual = pedir(); sha = actual["sha"]; txt = base64.b64decode(actual["content"]).decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code != 404: raise
        sha, txt = None, "fecha,columna,altura,fuente,nota\n"
    ya = {tuple(l.split(",")[:2]) for l in txt.splitlines()[1:] if l.strip()}
    nuevas = []
    ahora = datetime.now().strftime("%d/%m %H:%M")
    for clave, col, usa in PNA_PUERTOS:
        if usa and col in pna and (pna[col][0], col) not in ya:
            f, v, nombre = pna[col]
            nuevas.append(f"{f},{col},{v:.2f},PNA,leída por la PC el {ahora} ({nombre})")
    if not nuevas:
        print(f"{ahora} Prefectura: sin alturas nuevas (Barranqueras {pna.get('H_Barranqueras')})"); return 0
    txt = txt.rstrip("\n") + "\n" + "\n".join(nuevas) + "\n"
    cuerpo = {"message": f"Prefectura desde la PC: {len(nuevas)} altura(s) nueva(s)", "content": base64.b64encode(txt.encode()).decode()}
    if sha: cuerpo["sha"] = sha
    pedir("PUT", cuerpo)
    print(f"{ahora} Prefectura → GitHub: " + "; ".join(n.split(",")[1] + " " + n.split(",")[0] + " " + n.split(",")[2] for n in nuevas))
    return 0


def main():
    ap = argparse.ArgumentParser(description="Servidor local del simulador de Barranqueras")
    ap.add_argument("--puerto", type=int, default=PUERTO_FIJO)
    ap.add_argument("--no-navegador", action="store_true", help="no abrir el navegador")
    ap.add_argument("--actualizar", action="store_true", help="actualizar la base y salir")
    ap.add_argument("--sin-ml", action="store_true", help="no recalcular machine learning al actualizar")
    ap.add_argument("--excel", action="store_true", help="solo regenerar el Excel de pronósticos y salir")
    ap.add_argument("--pna-a-github", action="store_true", help="leer Prefectura en esta PC y mandar las alturas nuevas a GitHub")
    a = ap.parse_args()
    if a.pna_a_github:
        try:
            sys.exit(pna_a_github())
        except Exception as e:
            print(f"{datetime.now():%d/%m %H:%M} Prefectura → GitHub: error {type(e).__name__}: {e}"); sys.exit(1)
    print(f"Carpeta del proyecto: {BASE}")
    inicializar()
    if a.excel:
        print("pronósticos del día guardados:", guardar_pronosticos())
        print("pronósticos reconstruidos:", reconstruir_pronosticos())
        print("Excel:", generar_excel_pronosticos())
        sys.exit(0)
    if a.actualizar:
        actualizar(not a.sin_ml)
        sys.exit(0 if ESTADO["estado"] == "ok" else 1)
    if not INDEX.exists():
        sys.exit(f"No encuentro el simulador {INDEX}. Verificá que exista la carpeta 'servidor' con index.html.")
    if es_simulador(a.puerto):                   # ya estaba abierto: solo abre el navegador
        url = f"http://127.0.0.1:{a.puerto}/"
        print(f"\n  El simulador ya está funcionando en  {url}  (en otra ventana). Lo abro en el navegador.")
        if not a.no_navegador:
            webbrowser.open(url)
        time.sleep(3); return
    srv = None
    for p in range(a.puerto, a.puerto + 20):
        if puerto_ocupado(p):
            print(f"El puerto {p} lo usa otra aplicación, pruebo el siguiente…"); continue
        try:
            srv = Servidor(("127.0.0.1", p), Manejador); break
        except OSError:
            print(f"El puerto {p} está ocupado, pruebo el siguiente…")
    if srv is None:
        sys.exit("No hay puertos libres entre %d y %d. Probá con --puerto 9100" % (a.puerto, a.puerto + 19))
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    if srv.server_address[1] != a.puerto:
        print(f"\n  ATENCIÓN: el puerto fijo {a.puerto} lo usa otra aplicación; esta vez se usa {srv.server_address[1]}.")
    print("\n  Simulador de Barranqueras funcionando en  " + url)
    print("  (usá esta dirección exacta; 'localhost' puede llevar a otra aplicación de la PC)")
    print("  Dejá esta ventana abierta. Para detenerlo: Ctrl+C o cerrar la ventana.\n", flush=True)
    if not a.no_navegador:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor detenido.")


if __name__ == "__main__":
    main()
