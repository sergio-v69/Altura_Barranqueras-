# Altura del Paraná en Puerto Barranqueras

**App:** https://sergio-v69.github.io/Altura_Barranqueras-/ — pronóstico de altura, alerta aguas arriba, Canal 16 (cota MOP) y simulador de caudales. Se instala en el celular desde el navegador: en Android, menú ⋮ → «Instalar app» (o «Agregar a pantalla principal»); en iPhone, Safari → Compartir → «Agregar a inicio». Funciona sin conexión con los últimos datos descargados.

**Actualización automática:** `.github/workflows/actualizar.yml` corre dos veces por día (11:37 y 18:07, hora argentina): baja los datos del INA y la ONS, recalcula machine learning, regenera `docs/data.json` y el Excel de pronósticos (`docs/Pronosticos_Barranqueras.xlsx`) y guarda los cambios. Se puede correr a mano en la pestaña *Actions* → «Actualizar datos de Barranqueras» → *Run workflow*.

---

# Modelo de altura del Paraná en Barranqueras

Este proyecto estima la altura del Paraná en Barranqueras a partir de tres caudales: el que descarga Itaipú, el del río Iguazú y el del río Paraguay. Los datos son oficiales y diarios, la calibración cubre 2006–2018 y la validación 2019–2026.

Para regenerar todos los resultados y figuras: `python modelo_barranqueras.py` (requiere pandas, numpy, scipy y matplotlib). Tarda unos 3 minutos.

## 1. Datos (carpeta `datos/`)

| Archivo | Variable | Estación / fuente oficial | Unidad | Período | Frecuencia |
|---|---|---|---|---|---|
| ONS_Itaipu_Iguazu_… | Q defluente, afluente y vertido; nivel del embalse | Itaipú, operador nacional brasileño (ONS), conjunto «Dados Hidráulicos por Reservatório» | m³/s, m | 2000–01/10/2026 | diaria |
| ONS_Itaipu_Iguazu_… | Q defluente y afluente | Salto Caxias y Baixo Iguaçu (río Iguazú), ONS | m³/s | 2000– (Baixo Iguaçu desde 2018) | diaria |
| INA_PNA_… | H media diaria | Barranqueras, Corrientes, Puerto Pilcomayo, Formosa, Bermejo y Andresito: escalas de Prefectura Naval Argentina (PNA) publicadas en el sistema de alerta del INA (a5) | m (escala local) | 1970–01/10/2026 (Formosa desde 2006) | diaria |
| INA_PNA_… | Q medio diario | Andresito (Iguazú), Yacyretá afluente y efluente, Puerto Pilcomayo (Paraguay), Corrientes, Barranqueras (INA a5) | m³/s | Andresito y Yacyretá afluente desde 2006; Yacyretá efluente desde 1994; Pilcomayo desde 1970 | diaria |
| serie_integrada_… | Unión de las dos fuentes, por fecha | — | — | 2000–2026 | diaria |

Endpoints utilizados:
- `https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/dados_hidrologicos_di/DADOS_HIDROLOGICOS_RES_{año}.csv`
- `https://alerta.ina.gob.ar/a5/obs/puntual/observaciones?series_id={id}&timestart=…&timeend=…`

IDs de las series INA utilizadas:

| Serie | ID |
|---|---|
| H Barranqueras | 26262 |
| H Corrientes | 26261 |
| Q Corrientes | 26616 |
| Q Yacyretá efluente | 26685 |
| Q Yacyretá afluente | 26684 |
| Q Andresito | 26605 |
| H Andresito | 26250 |
| H Pilcomayo | 26297 |
| Q Pilcomayo | 26652 |
| H Formosa | 26299 |
| Q Formosa | 26654 |
| H Bermejo | 26300 |
| Q Barranqueras | 26617 |

Limitaciones de los datos:
- Los caudales de Corrientes, Pilcomayo y Barranqueras salen de curvas H–Q y no de aforos directos.
- Los huecos del Iguazú en Andresito se rellenaron con Q Salto Caxias(t−1) × 1,13 y quedan marcados en la columna `Q_Iguazu_relleno`.
- El dato del 02/10/2026 (H = 4,07 m; Iguazú = 7.387 m³/s) es provisorio y sale del reporte diario del INA.
- Para el 01/10/2026, ONS informa una descarga de Itaipú de 12.771 m³/s y el INA de 14.300 m³/s. El modelo usa ONS y evalúa el valor del INA como escenario.

## 2. Retardos (correlación cruzada de variaciones diarias, 2006–2026)

| Tramo | Retardo de máxima correlación |
|---|---|
| Itaipú → Barranqueras | 4 días (respuesta repartida entre 3 y 6) |
| Iguazú (Andresito) → Barranqueras | 4 días |
| Itaipú → Yacyretá | 1 día |
| Yacyretá → Barranqueras | 3 días |
| Paraguay (Puerto Pilcomayo) → Barranqueras | 0 a 1 día, con respuesta lenta y difusa |

## 3. Modelo M1 (híbrido: tránsito Muskingum + curva H–Q)

```
I(t)  = Q_Itaipú(t−3) + 1,058 · Q_Iguazú(t−2)
O(t)  = 0,109·I(t) + 0,109·I(t−1) + 0,782·O(t−1)        (Muskingum, K = 4,1 d, X ≈ 0: embalse lineal)
Qt(t) = O(t) + 1,107 · Q_Paraguay(t) − 2.472
H(t)  = 2,420 + 4,223 · ln(Qt / 10.000)                 [m, escala PNA Barranqueras]
```

Interpretación física de los parámetros:
- Los retardos puros son de 2 a 3 días y se suman a un almacenamiento con tiempo de residencia de unos 4 días (Yacyretá y la planicie).
- Los coeficientes cercanos a 1 indican que cada m³/s aporta casi lo mismo venga de donde venga. Lo que cambia es cuándo llega.
- La curva logarítmica hace que un mismo caudal extra suba menos el río cuando ya está alto: unos 37 cm por cada 1.000 m³/s con el río en 3 m, y unos 18 cm con el río en 6 m.

**Modelo M2** (alternativo): regresión con retardos distribuidos sobre √Q, con 0 a 10 días para Itaipú y el Iguazú y 0 a 5 días para el Paraguay. Los coeficientes están en `resultados/M2_coeficientes.csv`.

**Modelo M3** (operativo): toma la altura observada hoy y le suma el cambio que predice M1: `H(t+h) = H_obs(t) + g_h·[H_M1(t+h) − H_M1(t)] + r_h`. Así corrige el sesgo del día.

## 4. Validación

| Modelo | Período | NSE | RMSE | Sesgo |
|---|---|---|---|---|
| M1 | Calibración 2006–2018 | 0,90 | 0,35 m | −0,03 m |
| M1 | Validación 2019–2026 | 0,75 | 0,62 m | −0,36 m |
| M2 | Validación 2019–2026 | 0,85 | 0,48 m | +0,05 m |
| M1 | Crecida 2015–16, excluida de la calibración | 0,96 | 0,28 m | +0,02 m |

En la crecida 2015–16, el pico modelado fue 7,44 m y el observado 7,31 m.

Pronóstico operativo M3 (RMSE en la validación 2019–2026):

| Horizonte | M3 | Persistencia (repetir la altura de hoy) |
|---|---|---|
| 1 día | 13 cm | 15 cm |
| 3 días | 28 cm | 33 cm |
| 7 días | 44 cm | 49 cm |

Observaciones:
- En la bajante extraordinaria 2019–2022, M1 subestima entre 30 y 50 cm en aguas bajas. Es compatible con un cambio en la relación altura–caudal en esos niveles (cauce, sedimentos) y con aportes intermedios que el modelo no incluye.
- El período de validación no contiene crecidas mayores a 6 m sostenidas. Las crecidas se validaron aparte con el evento 2015–16.

## 5. Pronóstico actual (`resultados/pronostico_actual.csv`, Figura 7)

Lo genera el script en cada corrida, con los caudales futuros según el escenario elegido. El INA no publica un pronóstico de esos insumos. Los escenarios de caudal sostenido están en `escenarios_equilibrio.csv`.

## 6. Actualización

1. Volver a bajar las series de ONS y del INA.
2. Regenerar `datos/serie_integrada_diaria_2000_2026.csv`.
3. Actualizar `PROVISORIOS` en el script.
4. Correr el script.

Desde la sección 13, los pasos 1 y 2 los hace el servidor local con un botón.

## 7. Pendiente para mejorar la precisión

- Incorporar aportes intermedios: arroyos de Misiones y la cuenca incremental Itaipú–Yacyretá.
- Incorporar la precipitación observada y pronosticada (SMN, CPTEC).
- Incorporar la operación programada de Itaipú y Yacyretá.
- Reemplazar la persistencia de insumos por los pronósticos de caudal del INA y del ONS.
- Recalibrar la curva H–Q por subperíodos para capturar los cambios del cauce.

## 8. Fuentes adicionales incorporadas (2.ª etapa)

| Fuente indicada | Qué se obtuvo | Uso | Limitación |
|---|---|---|---|
| DMH Paraguay – nivel de río convencional (meteorologia.gov.py) | Niveles de los últimos 15 días en 12 estaciones de los ríos Paraguay y Paraná (`DMH_Paraguay_niveles_ultimos15dias.csv`) | Situación actual | El filtro de fechas del sitio no devuelve el histórico |
| MADES – SIAGUAPY (siaguapy.mades.gov.py) | Series diarias oct-2021 a oct-2026 de Asunción, Pilar, Alberdi, Humaitá, Paso de Patria, Ita Corá, Ayolas, Encarnación, Ciudad del Este, etc. (`MADES_SIAGUAPY_niveles_diarios_2021_2026.csv`); umbrales de alerta | Contraste entre fuentes y estado del río Paraguay | El endpoint JSON entrega solo los últimos 5 años, aunque la ficha declara datos desde 1932. Los zips de cuencas e hidrología del inventario vienen sin el archivo .shp |
| ANNP – máximos y mínimos anuales de Asunción, 1980–2026 | Transcripción del gráfico publicado (`ANNP_Asuncion_max_min_anual_1980_2026.csv`) | Figura 15: comparación de crecidas Paraguay/Paraná | Transcripción manual de etiquetas; 2026 es parcial |
| INA – catálogo de información hidrológica y geoserver | Límite de la Cuenca del Plata, tramos fluviales y 274 subcuencas (GeoJSON en `gis/`); pronóstico oficial del 02/10 (`INA_pronostico_oficial_2026-10-02.csv`); series de Itá Ibaté, Ituzaingó y Posadas | Mapas, M4 y comparación con el pronóstico oficial | Geometrías simplificadas para graficar |
| INA – SIyAH (ina.gov.ar/siyah) | Descripción institucional del sistema de alerta | Contexto | Sin datos descargables |
| CIC Plata – subcuencas | Descripción de las subcuencas; menciona el remanso del Paraná sobre el Paraguay | Hipótesis verificada en la Figura 14 | Sin capas ni datos |
| Itaipú – hidroinformática | — | — | El portal no cargó en el navegador |
| Marco Três – itaipu_reservatorio | 103 días de nivel y caudales (fuente ONS) | Contraste: coincide con ONS (01/10: 11.667 turbinado + 1.104 vertido = 12.771 m³/s) | Copia de ONS, solo desde jun-2026 |
| StoryMap «Paraguay's Water Information System» | Descripción del sistema de información (calidad de agua, ODS 6) | Contexto | Sin datos hidrométricos |
| Relieve: AWS Terrain Tiles (SRTM/GMTED) | Modelo digital de elevación de 0,05° (≈5 km) entre 62–44 °O y 14–32 °S (`gis/DEM_terrarium_005deg.npz`) | Mapas 1–3 y perfil longitudinal | Resolución regional: no sirve para delimitar la planicie de inundación local |

## 9. Hallazgos de la 2.ª etapa

- **Remanso (Figura 14).** Solo el caudal del Paraguay explica el 74 % de la variación del nivel en Puerto Bermejo. Si se agrega el nivel de Barranqueras, la explicación sube al 88 %. Cada metro que sube Barranqueras eleva unos 0,63 m al Paraguay en Bermejo. En sentido inverso, el efecto sobre Barranqueras es débil: el residuo de M1 tiene una correlación de −0,17 con la altura en Formosa.
- **Consistencia entre fuentes.**
  - Pilar (DMH/MADES) contra Puerto Bermejo (PNA): correlación 0,93 y diferencia media de 0,63 m, porque son escalas distintas. Hay 128 días con desvíos mayores a 1 m.
  - Paso de Patria (DMH) contra Itá Ibaté (PNA): correlación 0,81 y diferencia media de 1,49 m. Hay 326 días con desvíos mayores a 1 m.
  - No se mezclan escalas: cada serie se usa con su propio cero.
- **Modelo M4 (corto plazo, estaciones intermedias).** Pronostica `ΔH_Barranqueras(t+h)` con las variaciones de Itá Ibaté (2 días aguas arriba), de Formosa y el incremento de M1. En la validación 2019–2026:

| Horizonte | M4 | Persistencia | M3 |
|---|---|---|---|
| 1 día | 9 cm | 15 cm | 13 cm |
| 2 días | 14 cm | 26 cm | 21 cm |
| 3 días | 20 cm | 33 cm | 28 cm |

- **Crecidas del Paraguay y del Paraná (Figura 15).** Los máximos anuales de Asunción y de Barranqueras tienen una correlación de 0,69. Las grandes crecidas de Barranqueras (1983, 1992, 1998, 2014–16, 2019) coinciden con crecidas del Paraguay.
- **Comparación con el INA (Figura 16).** El pronóstico oficial del 02/10 para Barranqueras da 4,33 m el 06/10 (rango 4,10–4,90) y 5,82 m el 13/10 (rango 5,20–6,20). M4 ve una leve baja hasta el 03–04/10, porque Itá Ibaté viene bajando. Después, M1 marca el ascenso por el pulso del Iguazú. El INA da valores más altos al 13/10 porque incorpora lluvia pronosticada, que este modelo no usa.

## 10. Productos gráficos

| Producto | Contenido |
|---|---|
| M01 | Mapa del sistema |
| M02 | Mapa hipsométrico con curvas de nivel |
| M03 | Subcuencas por fuente |
| F01–F07 | Series, retardos, validación, horizonte, sensibilidad y pronóstico |
| F11 | Perfil longitudinal |
| F12 | Modelo conceptual |
| F13 | Modelo matemático |
| F14 | Remanso |
| F15 | Máximos anuales ANNP |
| F16 | Comparación con el pronóstico del INA |

**Mapa de planicie de inundación: no se elaboró.** Hace falta un modelo de elevación de 30 m o menos (SRTM 1", ALOS, LiDAR del IGN), más la cota del cero de la escala de Barranqueras, que no está publicada en INA a5. Sin esos datos, el mapa no tendría sustento técnico.

Para correr: `python modelo_barranqueras.py` y luego `python analisis_complementario.py`.

## 11. Etapa de machine learning (carpeta `ml/`)

Se corre con `python ml/ml_barranqueras.py`, luego `python ml/ml_iter2.py` y por último `python ml/figuras_ml.py`.

**Validación (walk-forward, 2019–2026).** Cada 1 de enero se reentrena con todos los datos anteriores y se predice el año siguiente. Ningún resultado usa datos posteriores a la fecha del pronóstico. Los hiperparámetros y los pesos del ensamble se eligieron solo con el período 2016–2018.

### A) Simulación con caudales solamente

| Modelo | RMSE | NSE | Sesgo |
|---|---|---|---|
| M1 original (calibrado una vez) | 0,62 m | 0,75 | −0,36 m |
| M1b: dos almacenamientos + remanso del Paraguay, recalibrado cada año | 0,47 m | 0,86 | −0,16 m |
| M1b + LightGBM sobre el residuo | 0,43 m | 0,88 | −0,07 m |
| Apilado (M1b + LightGBM y Ridge) | 0,43 m | 0,88 | −0,11 m |
| Red neuronal MLP sola | 0,80 m | 0,57 | — |

- La mejora de M1b viene de **recalibrar cada año**, que absorbe los cambios del cauce. Con parámetros fijos de 2006–2018, M1b rinde igual que M1.
- La red neuronal sola rinde peor que la ecuación física: sin física de base, el aprendizaje automático extrapola mal.

### B) Pronóstico a 1–7 días: RMSE en cm

| Días | Persistencia | M3 | M4 | Ecuación Lasso | **LightGBM** |
|---|---|---|---|---|---|
| 1 | 15 | 13 | 9 | 9 | **8** |
| 2 | 26 | 21 | 14 | 12 | **10** |
| 3 | 33 | 28 | 20 | 16 | **12** |
| 4 | 39 | 34 | 27 | 22 | **18** |
| 5 | 42 | 39 | 32 | 29 | **24** |
| 6 | 45 | 42 | 37 | 35 | **30** |
| 7 | 49 | 44 | 41 | 40 | **35** |

- **Variables más útiles:** el incremento de M1 con caudales conocidos, la variación de Itá Ibaté, Formosa y Corrientes, la diferencia de nivel entre Itá Ibaté y Barranqueras, y las variaciones del Iguazú y de Yacyretá.
- **Error por régimen a 3 días:** 12 cm en aguas medias, 10 cm en crecida moderada y 11 cm por encima de la alerta. La persistencia, en cambio, da 46 cm por encima de la alerta.
- **Bandas de incertidumbre:** con los cuantiles de LightGBM sin calibrar, la banda del 90 % cubre solo el 78–81 % de los casos. Con la calibración conformal (que usa solo años anteriores) llega al 88–89 %.
- **Ecuación legible:** la regresión Lasso sobre una biblioteca de términos, al estilo SINDy, da una ecuación por horizonte. Sus coeficientes están en `ml/resultados/iter2_resumen.json`.

### Límites

- Más allá de 4 días, el error depende de la lluvia futura. El INA guarda solo unos 100 días de precipitación areal observada y pronosticada, así que no alcanzó para entrenar. Con una serie larga de lluvia (por ejemplo CHIRPS o ERA5) se podría bajar el error a 5–7 días.
- Hay 22 días por encima de la alerta en la validación: es una muestra chica para crecidas grandes.

**Simulador:** desde la sección 14 la ecuación principal es M5 (ver sección 20 para la forma vigente); M1b queda como referencia. Además muestra el pronóstico ML a 7 días.

## 12. Calibración Montecarlo (carpeta `montecarlo/`)

Se corre con `python montecarlo/montecarlo_barranqueras.py` y tarda menos de 1 minuto. Genera las figuras F21 a F24 y los resultados en `montecarlo/resultados/`.

**Ecuación**

    Qt = Musk[Q_Itaipú(t−τI); KI] + λ·Musk[Q_Iguazú(t−τG); KG] + μ·Q_Paraguay
    H  = β0 + β1·ln(Qt/10⁴) + β2·ln²(Qt/10⁴) + β3·Q_Paraguay/Qt + β4·ΔlnQt(7 d) + ε
    ε(t) = φ·ε(t−1) + η   (error con memoria, AR(1))

**Método**

- **Simulaciones:** 10.000 corridas.
- **Parámetros no lineales (KI, KG, λ, μ, τI, τG):** se sortean de distribuciones uniformes.
- **Error de medición:** se agrega ruido lognormal a los caudales (5 % para ONS y 8 % para las curvas de PNA) y ±2 cm a las alturas.
- **Coeficientes β:** se estiman por mínimos cuadrados sobre un remuestreo por bloques de 90 días del período 2006–2014.
- **Selección GLUE:** se conserva el 20 % de las corridas con mejor NSE en 2015–2018, ponderadas por NSE⁵.
- **Validación:** independiente, 2019–2026.

**Resultados en la validación 2019–2026**

| Medida | Valor |
|---|---|
| RMSE | 0,50 m |
| R² | 0,86 |
| NSE | 0,83 |
| KGE | 0,89 |
| Cobertura de la banda 90 % | 85 % |

- **Días sobre la alerta:** detecta el 55 % (POD) y el 14 % de sus avisos son falsas alarmas (FAR).
- **Días de aguas bajas:** detecta el 89 %, con un 19 % de falsas alarmas.
- **Parámetros bien definidos:** β1, λ y φ.
- **Términos no identificables:** β2, β3 y β4 tienen intervalos que incluyen el cero.

## 13. Servidor local y actualización diaria (carpeta `servidor/`)

**Cómo usarlo (Windows):** doble clic en `servidor\iniciar_servidor.bat`. Busca Python (3.8 o más nuevo), ofrece instalar las bibliotecas de machine learning si faltan, levanta el servidor y abre el simulador en el link fijo **`http://127.0.0.1:18642/`** (también crea el acceso directo «Simulador Barranqueras»). Si el simulador ya estaba abierto, solo abre el navegador. Si otra aplicación ocupara ese puerto, avisa y usa el siguiente libre; el puerto fijo se cambia en la línea `set "PUERTO=18642"` del .bat. Hay que dejar abierta la ventana negra mientras se usa. Si el .bat no funciona, desde una consola en la carpeta del proyecto:

```
python servidor\servidor_barranqueras.py
```

Opciones: `--puerto 18642` (puerto a usar; si está ocupado prueba solo los 19 siguientes), `--no-navegador`, `--sin-ml`, `--actualizar` (actualiza y sale, sin abrir nada).

**Botón «Actualizar datos del día»** (arriba a la derecha del simulador):

1. Descarga del INA/PNA (API a5 de alerta.ina.gob.ar) las alturas medias diarias de Barranqueras, Corrientes, Itá Ibaté, Ituzaingó, Posadas, Formosa, Pto. Bermejo y Pto. Pilcomayo y los caudales de Andresito, Pto. Pilcomayo, Yacyretá y Corrientes, desde 15 días antes del último dato guardado. Si la media del día todavía no se publicó, usa las lecturas de escala de ese día; la media las reemplaza en la siguiente actualización.
2. Descarga del ONS los caudales de Itaipú (descarga y vertido), Salto Caxias y Baixo Iguaçu. El ONS publica con 1–2 días de demora: hasta que llega el dato, el simulador repite el último caudal de Itaipú y lo indica («ONS al dd/mm»).
3. Descarga el último pronóstico oficial del INA para Barranqueras y Corrientes.
4. Guarda todo en `datos/barranqueras.db` (SQLite) y reescribe `datos/serie_integrada_diaria_2000_2026.csv`, así los scripts de modelación usan los datos nuevos.
5. Reentrena el machine learning con todos los datos y pronostica 1–7 días (`ml/pronostico_operativo.py`, alrededor de 1 minuto). Usa los hiperparámetros, pesos y ajuste conformal elegidos en la validación 2019–2026; no repite esa búsqueda.
6. El navegador recarga los datos y recalcula M1b, M1 y Montecarlo desde la nueva altura.

El enlace «Descargar base (CSV)» baja la serie diaria completa. Para actualizar sin abrir el simulador (por ejemplo con el Programador de tareas de Windows, una vez por día después de las 11 h, cuando el PNA ya publicó la lectura), usar `servidor\actualizar_datos.bat`; deja el registro en `servidor\actualizacion.log`.

La primera vez el servidor crea la base a partir del CSV (unos segundos). Para volver a empezar, borrar `datos\barranqueras.db`. El archivo `simulador/simulador_barranqueras.html` sigue funcionando solo, con los datos al 02/10; si se abre `servidor/index.html` sin servidor muestra esos mismos datos y desactiva el botón.

**Limitaciones:** el servidor solo escucha en la propia PC (127.0.0.1). Depende de que las API del INA y del ONS sigan con el formato actual; si alguna falla, el registro de la descarga dice cuál y el resto se actualiza igual. Los parámetros de M1b, Montecarlo y del machine learning no se recalibran en cada actualización: conviene volver a correr `ml/ml_iter2.py` y `montecarlo/montecarlo_barranqueras.py` una vez por año.


## 14. Modelo en cascada M5 (Yacyretá + Paraguay inferior; carpeta `cascada/`)

Estructura propuesta: el control directo de Barranqueras es **Yacyretá + Paraguay inferior**; Itaipú, Porto Primavera y Jupiá son señales anticipatorias y no se suman dos veces con Yacyretá; Iguazú/Andresito agrega pulsos antes de Yacyretá; Pilcomayo/Bermejo representan el estado del Paraguay (retardo 0 = fase local y remanso).

Datos nuevos: `datos/ONS_Jupia_PortoPrimavera_Itaipu_2000_2026.csv` (ONS, defluente y afluente diarios 2000–02/10/2026) e `datos/INA_Q_PuertoBermejo_35887.csv`. La serie de caudal de Puerto Bermejo (35887) **no se usa**: tiene valores en cero 2007–2015 y termina el 31/08/2025; para el Paraguay inferior se usan Q Pilcomayo y la altura de Bermejo.

Ecuación vigente (calibrada 2006–2025 con la forma adoptada en la auditoría de la sección 20; `cascada/resultados/parametros_M5_simulador.json`). La versión inicial tenía en el nivel 1 un factor 0,085 para el Paraguay, una constante de 2.187 m³/s y un término de remanso 4,10·Q_Paraguay/Q_t; se reemplazó porque esos parámetros no se podían separar:

```
Nivel 2  Q_Yacyretá(t) = Musk[Q_Itaipú(t)], K=1,45 d + 1,383·Musk[Q_Iguazú(t)], K=1,57 d + 603
Nivel 1  Q_t(t)        = Musk[Q_Yacyretá(t−2)], K=3,34 d + Q_Paraguay
         H(t)          = 1,371 + 4,516·ln(Q_t/10.000) + corrección
```

En el simulador, Yacyretá se usa medido hasta el último dato y, hacia adelante, como último valor + cambio producido por Itaipú e Iguazú. Tiempo de viaje implícito: Yacyretá→Barranqueras, retardo 2 d + K 3,34 d (centroide ≈ 5,3 d; 50 % del efecto a 3,9 d); Itaipú→Barranqueras, 50 % a 5,4 d y 95 % a 13,4 d (El Niño: 6,3 y 17,4 d). La tabla de señales del simulador usa estos tiempos al 50 %.

Retardos de máxima correlación de las variaciones semanales (`cascada/lags.py`): Yacyretá ef.→Barranqueras 4 d, Itaipú 6 d, Andresito 5 d, Porto Primavera 8 d, Jupiá 10 d, Pilcomayo 0 d.

**Validación walk-forward 2019–2026 (simulación):** M5 en cascada solo con Itaipú/Iguazú/Paraguay **RMSE 0,43 m, NSE 0,88, sesgo −0,02 m** (M1b 0,47 m). Con Yacyretá medido: **0,29 m, NSE 0,94** (forma vigente; la inicial daba 0,43 y 0,30 m). M5 reemplaza a M1b como ecuación principal del simulador, del servidor y de la app.

Pronóstico con corrección de estado (RMSE en m, parámetros 2006–2018):

| Días | Persistencia | M1b | M5 | M5 + Porto Primavera |
|---|---|---|---|---|
| 1 | 0,15 | 0,13 | 0,08 | 0,08 |
| 2 | 0,26 | 0,22 | 0,12 | 0,12 |
| 3 | 0,33 | 0,28 | 0,14 | 0,14 |
| 4 | 0,39 | 0,33 | 0,20 | 0,20 |
| 5 | 0,42 | 0,37 | 0,31 | 0,31 |
| 6 | 0,45 | 0,42 | 0,41 | 0,42 |
| 7 | 0,48 | 0,47 | 0,50 | 0,51 |
| 10 | 0,62 | 0,57 | 0,59 | 0,60 |
| 14 | 0,71 | 0,75 | 0,80 | 0,79 |

M5 es mucho mejor hasta 4–5 días (lo que tarda en llegar el agua ya medida en Yacyretá); a 6 días empata y desde el día 7 ya no supera a la persistencia ni a M1b, por eso el simulador muestra ese tramo como escenario. Porto Primavera/Jupiá no mejoran el pronóstico porque Itaipú regula su descarga (nivel 3: NSE 0,26 para el afluente de Itaipú); se muestran como señales de alerta temprana. Como variables de LightGBM, las nuevas series mejoran 2–6 mm a 1–4 días (`cascada/resultados/lgbm_con_nuevas_series.csv`): no se cambió el modelo de machine learning.

**Gráfico de caudales del panel Yacyretá + Paraguay** (07/10/2026). Además de Yacyretá (erogado) y el Paraguay (Pilcomayo) muestra Itaipú, Iguazú (Andresito), Porto Primavera y Jupiá; Yacyretá afluente, Baixo Iguaçu y Salto Caxias están ocultos por defecto y se activan desde la leyenda (cada ítem muestra el último valor medido y se hace clic para mostrarlo u ocultarlo). La escala es *automática*: pasa a logarítmica cuando el mayor caudal del día es más de 4 veces el menor (por ejemplo Yacyretá 18.000 contra Paraguay 1.600), para que los ríos chicos no queden aplastados contra el eje; también se puede fijar lineal o logarítmica. Las líneas rayadas después de «hoy» son el escenario de los controles (Yacyretá y Paraguay del panel; Itaipú e Iguazú del gráfico de arriba); las represas de Brasil solo se muestran medidas. El servidor envía estas series en `/api/data` (`QYa`, `QBI`, `QSC`, `QPP`, `QJ`).

## 15. Análisis restringido a El Niño (carpeta `el_nino/`)

Episodios El Niño según el ONI de NOAA (≥ +0,5 °C durante ≥ 5 trimestres móviles; `el_nino/ONI_NOAA_mensual.csv`). El episodio 2026 está en curso (ONI +2,16 en jul–sep 2026, El Niño fuerte) y se incluye.

- **Hidrología (2006–2026):** en El Niño la altura media en Barranqueras es 3,9 m contra 3,2 m; los días sobre 6 m pasan de 2 % a 9–10 %. Los caudales aumentan en el Iguazú (+32 %), el Paraguay (+35 %), Yacyretá (+15 %) e Itaipú (+10 %), pero **no en Porto Primavera (−2 %)**: el exceso de El Niño entra entre Porto Primavera e Itaipú, por el Iguazú y por el Paraguay.
- **Máximos anuales 1970–2025 por fase** (`maximos_anuales_por_fase_ENSO.csv`): El Niño fuerte (ONI ≥ 1,5; 7 años) mediana 7,31 m, superó 6 m el 100 % y 6,5 m el 86 % de las veces; El Niño débil/moderado 6,52 m; neutro 6,33 m; La Niña 5,69 m. Picos por episodio en `picos_Barranqueras_por_episodio_1970_2026.csv` (1983: 8,59 m; 1992: 8,25 m; 1998: 8,17 m; 2016: 7,31 m; 2023–24: 7,05 m el 10/11/2023). El pico llegó entre 1 mes antes y 5 meses después del máximo del ONI.
- **Previsión de Itaipú con Porto Primavera/Jupiá en El Niño:** mejora 6–12 % sobre la persistencia, igual que con todos los años; entrenar solo con El Niño no cambia nada.
- **M5 calibrado solo con El Niño** (validación dejando un episodio afuera, días de El Niño): simulación RMSE 0,43 m y sesgo −0,03 m, contra 0,45 m y −0,15 m de la calibración general. En pronóstico de 1–14 días no hay diferencia apreciable. Se incorporó al simulador y a la app como **«Calibración El Niño»**, activada por defecto (`el_nino/resultados/parametros_M5_El_Nino.json`). Con El Niño la onda viaja más lento: K Yacyretá→Barranqueras 4,8 d; mitad del efecto de Itaipú a ~6,3 días y 95 % a ~17 días (general: 5,4 y 13,4 días).

## 16. Picos de El Niño antes y después de Itaipú y Yacyretá (1906–2026)

Script `el_nino/represas_el_nino.py`; resultados en `el_nino/resultados/El_Nino_picos_por_periodo_1906_2026.csv` y Figura 25. Serie de Barranqueras desde 1906 y caudal en Corrientes desde 1904 (INA/PNA, `datos/INA_PNA_Barranqueras_H_Corrientes_Q_historico.csv`); ENSO: ONI de NOAA desde 1950 y Niño 3.4 HadISST (sin tendencia) antes. Períodos: 1906–1959 natural; 1960–oct 1982 embalses del alto Paraná sin Itaipú; oct 1982–ago 1994 con Itaipú; sep 1994–2026 Itaipú + Yacyretá. El caudal de Corrientes está en cero del 19/08/2021 al 09/08/2024 (y algunos días de 2010 y 2018): esos ceros se tratan como faltantes.

- Para una misma intensidad de El Niño, el pico no bajó después de las represas: desvío medio respecto de la relación ONI–pico de todo el siglo −0,11 m (natural), −0,16 m (embalses sin Itaipú), −0,13 m (Itaipú + Yacyretá). La década 1982–1994 (+1,12 m) reúne las crecidas de 1983, 1987 y 1992, de origen climático.
- Volumen de crecida sobre 25.000 m³/s en Corrientes: 1983 ≈ 290 km³, 1998 ≈ 94 km³, 2016 ≈ 69 km³, 1966 ≈ 87 km³, frente a un volumen útil de Itaipú del orden de 19 km³; Yacyretá es de pasada.
- Desde 1994, El Niño supera 6,5 m más seguido (60 % de los episodios contra 20 % en 1906–1959) y con más días sobre 6 m (47 contra 16). Parte se explica porque hoy, con el mismo caudal en Corrientes, Barranqueras marca más alto: +32 cm con 30.000 m³/s y ~+80 cm con 40.000 m³/s respecto de 1906–1959 (curva única 1994–2026; separando épocas, 2011–2026 da +0,37 y +0,57 m y 1982–1994 hasta +0,9 m: ver el informe técnico, tabla 3) (cambios del cauce, de la escala o de las curvas de caudal; no se puede separar con estos datos).

## 17. Picos mes a mes en los años El Niño (1906–2026)

Script `el_nino/mensual_el_nino.py`; tabla `el_nino/resultados/El_Nino_maximos_mensuales_Barranqueras.csv` (altura máxima de cada mes, jul–sep del año siguiente, para cada año hidrológico con El Niño en sep–feb) y Figura 26. 33 años El Niño 1906–2025 (12 fuertes, ONI ≥ 1,5) más 2026-27 en curso.

- Mediana del máximo mensual en El Niño fuerte: sep 3,5 m → oct 5,1 → nov 5,5 → dic 5,7 → ene 6,0 → feb 6,1 → mar 5,9 → abr 5,9 → may 5,3 → jun 4,7 m (todos los años: 3,0 m en sep y 5,0 m en feb).
- Probabilidad de que el máximo del mes supere 6 m en El Niño fuerte: oct 33 %, nov 42 %, dic–ene 50 %, feb 58 %, mar–may 42 %, jun 33 % (todos los años: 7–19 %).
- Mes del pico en los 12 fuertes: repartido de octubre a junio (ene, mar y jun dos veces cada uno). Los tres mayores llegaron tarde: 1983 (jun, 8,59 m), 1992 (jun, 8,25 m), 1998 (may, 8,17 m). Retraso típico respecto del máximo del ONI: 2 meses (rango −5 a +9).
- 2026: jul 4,09, ago 3,71, sep 4,53 m; el máximo de septiembre está por encima de la mediana de los El Niño fuertes (3,49 m).

## 18. Lluvias mensuales en la cuenca durante El Niño y en 2026 (carpeta `lluvias/`)

Fuente: NASA POWER (MERRA-2, precipitación corregida con pluviómetros), mensual 1981–2025 y diaria 2026 hasta el 3/10, en 23 puntos agrupados en seis subcuencas: Alto Paraná (Brasil), Iguazú, intermedia Itaipú–Corrientes, Paraguay alto (Pantanal), Paraguay bajo (Chaco) y Gran Resistencia. Normal: 1991–2020. Scripts `lluvias_el_nino.py` y `figura_lluvias.py`; Figura 27.

- En los El Niño fuertes (1982-83, 1991-92, 1997-98, 2009-10, 2015-16, 2023-24) llueve más de lo normal sobre todo en el Iguazú y la cuenca intermedia: mediana +58 % y +69 % en noviembre, +32 % y +56 % en febrero, +48 % y +33 % en marzo, +60 % y +51 % en abril; 5 de cada 6 años fuertes con noviembre, febrero y marzo lluviosos. En el Alto Paraná la señal es menor (+26 a +38 % en oct–nov y abr–may) y en el Paraguay alto casi no hay señal salvo mayo.
- La lluvia de octubre a mayo en el Iguazú y en la cuenca intermedia es la que mejor explica el pico anual de Barranqueras en años El Niño (correlación 0,79 y 0,75), más que la del Alto Paraná (0,52) o la del Paraguay (0,49–0,58).
- 2026: verano muy seco en toda la cuenca (enero −16 a −55 %; febrero entre −86 % en Resistencia y +2 % en el Paraguay alto); desde junio cambia: jul–sep +71 % en el Iguazú, +51 % en el Alto Paraná, +23 % en el Paraguay bajo; agosto +98 % en el Iguazú y +170 % en el Paraguay bajo, septiembre +88 % en el Alto Paraná y +73 % en el Iguazú. El julio–septiembre 2026 en el Iguazú se parece al de 2009 (+76 %), que terminó con 6,76 m en enero de 2010.

## 19. Verificación con el Reporte diario y el Informe hidrométrico del INA

En cada actualización (botón «Actualizar datos del día», `--actualizar` o GitHub Actions), después de la API a5 y del ONS, el servidor lee:

- **Reporte diario** (`alerta.ina.gob.ar/a5/diario/reporte_diario`, tabla HTML «Situación hidrológica»): alturas de Barranqueras, Corrientes, Pto. Pilcomayo y Formosa; caudales de Andresito, Yacyretá afluente y efluente, Itaipú, Guaíra y Confluencia, con su fecha.
- **Informe hidrométrico** (último `Cuadro_AAAAmesDD.pdf` enlazado en `ina.gov.ar/alerta/`): se guarda en `datos/INA_boletines/` y, como la tabla es una imagen, se lee por OCR (Tesseract si está instalado; si no, el OCR incluido en Windows 10/11). Si el OCR no coincide con el Reporte diario del mismo día, se marca «dudoso» y no se usa.

Si alguna de las dos páginas trae un día más nuevo que la base, se agrega (tabla `origen` de la base indica de dónde salió); cuando la API publica la media diaria de ese día, la reemplaza. Si es el mismo día, se comparan los valores. Itaipú, Guaíra y Confluencia del INA se guardan en columnas aparte (`Q_Itaipu_INA`, `Q_Guaira`, `Q_Confluencia`) solo para comparar: el modelo sigue usando la descarga de Itaipú del ONS, porque ambas fuentes difieren hasta un 10 %. El resultado queda en `datos/verificacion_ina.json` y en la tabla «Verificación con las páginas del INA» del simulador.


## 20. Auditoría independiente (octubre 2026) y ecuación vigente

Tres revisores independientes auditaron ecuaciones, código y números (detalle y estado en `AUDITORIA.md`). Cambios principales:

- **Ecuación M5, nivel 1:** `Q_t = Musk[Q_Yacyretá(t−2); K] + Q_Paraguay` y `H = a + b·ln(Q_t/10.000)` (3 parámetros). En la versión anterior μ (factor del Paraguay), q0 (constante) y c (remanso) no eran identificables (μ–c r = −0,96; q0 −1.913 → +2.187 entre calibraciones). Validación walk-forward 2019–2026: 0,293 m con Yacyretá medido (antes 0,299) y 0,430 m en cascada (antes 0,433); con parámetros fijos 2006–2018: 0,305 m (antes 0,374). Parámetros 2006–2025: K = 3,34 d, a = 1,371, b = 4,516 — prácticamente la curva H–Q de Corrientes 2011–2026 (1,17; 4,52). El Niño: K = 4,81 d, a = 1,391, b = 4,594.
- **Bandas P5–P95** del simulador: ahora salen del error del pronóstico operativo (±0,13 m a 1 día, ±0,22 m a 3 días, −0,73/+0,92 m a 7 días).
- **Horizonte:** desde el día 7 M5 no supera a la persistencia; el simulador sombrea como «escenario» lo que pasa de 6 días y el indicador de corto plazo pasó a 5 días.
- **Aguas altas:** validación dejando afuera cada crecida (`informe/validacion_crecidas.py`): error con Yacyretá medido 0,27–0,32 m en días ≥ 6 m (2009–10, 2014–16, 2023–24; 209 días).
- **Datos:** `ml/ml_barranqueras.despicar()` descarta lecturas aisladas de un día (03/03/2008, 16/07/2011, 07/10/2020).
- **Servidor:** salida UTF-8 en la consola (la actualización programada se cortaba con «→»), control de plausibilidad para valores leídos solo por OCR, fechas con zona horaria, columnas del CSV preservadas con bases viejas, control de origen en `/api/actualizar`, sin falso «sin conexión».
- Para recalcular todo: `cascada/modelo_cascada.py`, `cascada/validar_wf.py`, `cascada/parametros_finales.py`, `el_nino/analisis_el_nino.py`, `el_nino/parametros_el_nino.py`, `cascada/actualizar_simuladores.py`, `app_movil/fuente/construir_app.py app_movil/docs app_movil/docs/data.json`, `informe/formas_walkforward.py`, `informe/validacion_crecidas.py`, `informe/figuras_informe.py`, `node informe/construir_informe.js`. La verificación automática es `verificacion/verificar_todo.py`.

## 21. Alerta temprana aguas arriba (Itaipú + Iguazú)

Se calcula sola en cada actualización del servidor, en los dos simuladores y en la app, **siempre con los caudales medidos del día** (no con los controles). Aparece como un recuadro arriba de todo, y el servidor la escribe en el registro de la actualización y en `datos/alerta_aguas_arriba.json` (también va en `/api/data` como `alerta_aa`).

Cómo funciona:
1. Se corre la ecuación M5 con Itaipú, Iguazú y Paraguay **mantenidos en su último valor medido**, con las dos calibraciones (general y El Niño), y se toma la más desfavorable.
2. **Umbral combinado**: el caudal de Itaipú + λ·Iguazú + q (aporte de los dos a Yacyretá) que, sumado al Paraguay del día, lleva a Barranqueras a 6,00 m (alerta) o 6,50 m (evacuación). Hoy: alerta ≈ 28.000 m³/s y evacuación ≈ 31.500 m³/s de Itaipú + Iguazú combinados.
3. **Niveles**: *normal*; *vigilancia* (el combinado llega al 90 % del umbral de alerta, o el equilibrio queda a menos de 0,5 m de la alerta, o la banda de error toca 6,00 m dentro de 7 días); *alerta* y *evacuación* (el modelo llega a 6,00 / 6,50 m dentro de 30 días o el combinado supera el umbral).
4. **Días de llegada**: primer día en que el modelo llega a 6,00 m y a 6,50 m, con el rango de la banda de error, y el pico o el nivel donde se estabiliza. Si el combinado ya supera el umbral pero Yacyretá medido todavía no subió (el modelo usa Yacyretá medido como ancla y por eso todavía no lo confirma), se informan los tiempos de viaje Itaipú → Barranqueras: 50 % del efecto en 5,4 días (El Niño 6,3) y 95 % en 13,4 días (17,4).

Lo que pasa de 6 días es escenario: supone que los caudales se mantienen y no incluye la lluvia futura. La lógica está escrita dos veces (JavaScript en `servidor/index.html`, copiada al simulador y a la app; Python en `servidor_barranqueras.py`) y `verificacion/verificar_todo.py` comprueba que las dos den lo mismo y que el nivel suba con los caudales.

## 22. Excel con la evolución de los pronósticos

En cada actualización (paso 7/7) el servidor guarda en la base (tabla `pronosticos_emitidos`) el pronóstico del día para los próximos 14 días —M5 con las dos calibraciones y machine learning— y reescribe **`pronosticos/Pronosticos_Barranqueras.xlsx`**. También se descarga desde el simulador (botón «Pronósticos (Excel)») o en `/descargas/pronosticos.xlsx`, y se puede regenerar sin actualizar con `py servidor_barranqueras.py --excel`.

Hojas:
- **Resumen**: último pronóstico día por día (M5 El Niño con banda P5–P95, M5 general, machine learning, INA oficial y estado frente a alerta/evacuación), la alerta aguas arriba y un gráfico con los últimos 30 días observados. Los niveles de referencia están en O6:O8 y se pueden cambiar.
- **Próximos 5 días**: tabla y gráfico de los próximos 5 días desde la última altura observada (M5 El Niño con valores rotulados y banda P5–P95, M5 general, machine learning y los días que publica el INA), con la variación prevista, la altura máxima de la banda y el margen hasta la alerta. Las líneas de alerta y evacuación aparecen en el gráfico cuando el pronóstico se acerca a menos de 1 m; si no, se aclara que quedan fuera de escala.
- **Canal 16**: nivel del canal 16 para hoy y los 14 días de pronóstico, con nivel = altura del puerto − desnivel (0,50 m por defecto, celda D4, editable) y su cota MOP (cero 41,59 m, celda D5), más el rango P5–P95 y las cotas según M5 general, machine learning e INA. Incluye la referencia del canal con el puerto en alerta y en evacuación y un gráfico de la cota MOP a 7 días.
- **Evolución M5 El Niño / M5 general / ML / INA**: matriz fecha pronosticada × día de emisión (últimas 30 emisiones), con la altura observada al lado. Leyendo una fila se ve cómo cambió el pronóstico para esa fecha a medida que se acercaba. Amarillo ≥ 6,00 m, rojo ≥ 6,50 m, gris = más de 6 días.
- **Historial**: todos los pronósticos en formato tabla (con filtros), con la altura observada y el error calculados por fórmula.
- **Errores**: N, sesgo y RMSE por anticipación (1 a 14 días) de cada método, comparados con la persistencia. Se actualiza solo a medida que llegan las alturas observadas.
- **Observado** y **Notas**.

La primera vez se reconstruyen los pronósticos M5 de los 30 días anteriores, cada uno solo con los datos que había ese día (en cursiva en las matrices). Si el Excel está abierto cuando corre la actualización, se guarda una copia con fecha y hora en el nombre. Requiere `openpyxl` (`py -m pip install openpyxl`); sin esa biblioteca la actualización sigue funcionando y el registro avisa que falta.

## 23. Gráfico de los próximos 5 días (simulador y app)

Panel «Próximos 5 días» arriba del simulador (servidor e independiente) y en la pestaña Hoy de la app. Muestra los últimos días observados, la altura de hoy y el pronóstico M5 día por día con el valor rotulado, el rango 90 % (P5–P95), machine learning y los días que publica el INA, más una tabla con el estado de cada día. Usa siempre los caudales medidos del día sostenidos —no los controles—, igual que la hoja «Próximos 5 días» del Excel. Las líneas de alerta y evacuación aparecen cuando algún valor (incluidas las bandas) queda a menos de 1 m de la alerta; si no, se indica el margen.

## 24. Botones de los gráficos: pantalla completa y copiar imagen

Cada gráfico del simulador (servidor e independiente) y de la app tiene arriba dos botones:
- **Pantalla completa**: abre el gráfico ampliado ocupando toda la pantalla (se cierra con Esc o con «Cerrar»). El gráfico principal y el de Yacyretá + Paraguay conservan su botón propio de pantalla completa, que incluye los controles.
- **Copiar imagen**: copia el gráfico como PNG nítido (2–3× la resolución de pantalla) con el título y la fecha de los datos, listo para pegar con Ctrl+V en WhatsApp, un correo o un informe. Si el navegador no permite copiar al portapapeles (por ejemplo, algunos celulares o páginas abiertas dentro de otra), descarga el PNG.

## 25. Sección «Canal 16» (simulador y app)

Panel «Canal 16 — nivel pronosticado (cota MOP)» debajo de «Próximos 5 días» en los dos simuladores y en la pestaña Hoy de la app. Calcula el nivel del canal como altura de Barranqueras − desnivel (0,50 m por defecto; se cambia en el campo «Desnivel puerto − canal 16» y el navegador lo recuerda) y lo muestra en **cota MOP (41,59 + nivel)**, para hoy (medido) y los próximos 7 días con el pronóstico M5 de caudales medidos sostenidos, su rango 90 %, machine learning e INA. Marca la cota del canal cuando el puerto está en alerta (47,09 m MOP con 0,50 m de desnivel) y en evacuación (47,59 m MOP). El día 7 es escenario. Equivale a la hoja «Canal 16» del Excel.

**Sistema de cotas (19/10/2026):** todos los gráficos, etiquetas, lecturas, el limnímetro, la sección Canal 16 y el Excel usan solo cota **MOP** (cero del Riachuelo, sistema de las defensas del Gran Resistencia): cota MOP = 41,59 + altura de la escala de Barranqueras. Alerta 6,00 m = 47,59 MOP · evacuación 6,50 m = 48,09 MOP · aguas bajas 1,93 m = 43,52 MOP.

## 26. Rangos de caudales extremos (29/10/2026)

Los controles de «Caudales futuros» llegan ahora hasta los valores extremos provistos por el usuario: Itaipú hasta 65.000 m³/s (vertedero 62.200), Iguazú hasta 47.000 (récord 46.300 del 09/06/2014), Paraguay hasta 16.000 y Yacyretá (panel Yacyretá + Paraguay) hasta 95.000 (vertedero Brazo Principal + Aña Cuá). Las barras muestran marcas en los umbrales y récords, y hay un escenario nuevo «Pulso Iguazú tipo 2014 (46.300)». La sección «Referencias de crecidas extremas y capacidades de vertedero» reproduce la tabla del usuario con una columna de contraste contra la base del proyecto: el pico de Itaipú (62.200 el 09/07/1983) y el de Yacyretá (53.000 en 1905) superan los máximos medidos en Corrientes esos años (45.832 y 50.043 m³/s, Paraguay incluido), y el Paraguay en Asunción (16.000) supera el máximo de Puerto Pilcomayo, aguas abajo (12.579 el 30/05/1983). Por encima de 39.200 m³/s de caudal total en Barranqueras la altura es extrapolación.

## 27. Prefectura Naval Argentina como fuente alternativa de alturas (13/12/2026)

En el paso 3/7 de cada actualización se lee una vez la tabla de https://contenidosweb.prefecturanaval.gob.ar/alturas/ (respetando su robots.txt). Si para Barranqueras, Corrientes, Formosa, Itá Ibaté, Ituzaingó, Posadas, Bermejo o Pilcomayo trae una altura de un día más nuevo que la base (INA), la agrega, salvo que el salto respecto del último valor supere 0,15 + 0,35·días m (máximo 1 m). Si es del mismo día, solo compara y registra la diferencia. Guarda además Paso de la Patria, Itatí, Empedrado, Bella Vista, Goya y Reconquista como puertos adicionales. Cada dato queda marcado con su fuente en la tabla `origen` de la base, y el detalle de la última lectura en `datos/pna_ultimo.json`.

## 28. Cantidad de datos previos en los gráficos (13/12/2026)

Los gráficos «Próximos 5 días», «Canal 16», «Altura en Barranqueras» (principal) y «Altura con los caudales de Yacyretá y del Paraguay» (con su gráfico de caudales) tienen arriba una botonera **Datos previos: 15 días · 1 mes · 2 meses · 3 meses · 6 meses · 1 año**. La elección de cada gráfico se recuerda en el navegador. En la app del celular la botonera está en «Próximos 5 días», «Canal 16», el gráfico de la pestaña Hoy y los tres gráficos de la pestaña Simular.

- El servidor manda ahora **400 días** (`DIAS_API = 400`: un año más 35 días de arranque), y también el `data.json` de la app. La base tiene la serie completa del último año sin huecos en altura y caudales, así que todos los rangos quedan habilitados. Si la base tuviera menos días, los botones que no alcanzan se desactivan.
- El simulador independiente (`simulador/simulador_barranqueras.html`) trae embebidos esos 400 días, actualizados al 13/12/2026.
- Con más de 60 días previos (gráficos principal y Yacyretá + Paraguay) o más de 7 días (5 días y Canal 16), el pasado se comprime a la izquierda y el pronóstico conserva su ancho, para que siga legible. Las fechas del eje se espacian solas: cada 7 días hasta 2 meses, cada 14 días hasta 3 meses, cada 30 días hasta 6 meses y cada 61 días para 1 año.
- El gráfico del Canal 16 muestra ahora también el nivel observado de los días previos (altura de Barranqueras menos el desnivel, en cota MOP).

### App del celular: simulador de Yacyretá + Paraguay y caudales de los ríos

La pestaña **Simular** de la app suma, debajo del simulador de Itaipú:

- **Altura con Yacyretá y Paraguay**: las mismas barras, escenarios y ecuación (nivel 1 de M5) que el simulador de escritorio; el código se copia de `servidor/index.html` al armar la app (`construir_app.py`, marcador `/*@@YP@@*/`). Muestra pico, altura a 5 días, equilibrio y los días que tarda en llegar a Barranqueras un cambio en Yacyretá.
- **Caudales de los ríos**: Yacyretá, Paraguay, Itaipú e Iguazú observados en los días previos elegidos (15 días a 1 año), y en línea punteada el escenario de Yacyretá y Paraguay.

## 29. Escala hidrométrica en cada gráfico de altura (13/12/2026)

Cada gráfico de altura lleva a la derecha una escala hidrométrica (limnímetro) con la misma escala vertical que el gráfico: marcas cada 10 cm y números cada 0,5 m o 1 m, la altura de hoy (raya gruesa) y el pico pronosticado (triángulo y relleno hasta el pico).

- **Próximos 5 días** y **Yacyretá + Paraguay**: escala PNA, y en la PC también la cota MOP de cada marca.
- **Canal 16**: escala del canal (cota MOP − 41,59), al costado del eje en cota MOP.
- **Gráfico principal**: conserva su limnímetro al lado, y ahora también aparece en la imagen que se copia con «Copiar imagen».
- **App del celular**: las escalas están en Próximos 5 días, Canal 16, el gráfico de Hoy y los dos gráficos de altura de Simular.

## 30. Botón «Restablecer» en los gráficos de los simuladores (13/12/2026)

Los gráficos que dependen de valores que se pueden cambiar tienen, junto a «Copiar imagen», un botón **Restablecer** que vuelve a los valores del día:

- Gráfico principal (simulador de Itaipú, Iguazú y Paraguay) y, en la app, «Altura simulada»: escenario «Sin cambios».
- «Altura con Yacyretá y Paraguay» y su gráfico de caudales: «Sin cambios» de Yacyretá y Paraguay (caudales de hoy, 3 días para cambiar, sostenido, sin copiar el Paraguay).
- Canal 16: desnivel puerto − canal en 0,50 m.

## 31. Revisión de las curvas proyectadas (14/12/2026)

Se recalcularon todos los métodos con los datos al 13/12 (6,11 m) y se buscaron quiebres (cambios bruscos de pendiente de un día al otro):

- **Líneas centrales** (M5 general y El Niño, M1, mediana Montecarlo, Yacyretá + Paraguay, 5 días): suaves; la pendiente cambia menos de 2 cm/día entre días consecutivos. El cálculo en Python del servidor y en los simuladores da los mismos valores.
- **Bandas P5–P95 de M5** (corregido): se calculaban solo hasta 14 días y desde el día 15 quedaban congeladas, lo que hacía un quiebre en las curvas de máximo y mínimo probable; además los percentiles empíricos tenían escalones (días 4–6 y 8–10). Ahora `cascada/bandas_30_dias.py` recalcula el error del pronóstico operativo a 1–30 días con el mismo procedimiento de validación (general: 2019–2026; El Niño: dejando cada episodio afuera) y lo suaviza con un polinomio cúbico en escala log-log (desvío máximo respecto del percentil empírico: 0,12–0,20 m). Los días 1–14 reproducen los valores anteriores dentro de ese margen.
- **Cambios de caudal de los escenarios** (corregido): la transición era una rampa lineal, que al terminar producía un quiebre en la altura (por ejemplo, «Itaipú en alerta» quedaba plana y subía de golpe). Ahora es una transición en S de la misma duración.
- **Escala vertical**: el gráfico principal y el de Yacyretá + Paraguay ya no fuerzan el eje hasta aguas bajas (1,93 m) cuando la altura está lejos; la línea de aguas bajas aparece solo si entra en el rango.
- Sin cambios: el abanico Montecarlo se abre de golpe el día 1 (P95 +0,27 m) porque su ruido diario está calibrado sobre la simulación; el ML tiene ondulaciones de ±5 cm entre días porque cada horizonte es un modelo distinto; el INA son puntos semanales.

### App: «Próximos días con Yacyretá y Paraguay» (15/12/2026)

En la pestaña Hoy, debajo de «Próximos días», un gráfico con la altura calculada con los caudales del día de Yacyretá (efluente) y del Paraguay en Pto. Pilcomayo, sin cambios (misma ecuación que el simulador Yacyretá + Paraguay), con su banda P5–P95, la curva M5 sin cambios para comparar, los puntos del INA, la escala hidrométrica y la botonera de datos previos. No depende de lo que se mueva en la pestaña Simular.

### App: «Actualizar desde las fuentes oficiales» (17/12/2026)

En la pestaña Hoy, el botón **Actualizar desde las fuentes** pide a GitHub que corra ya la actualización completa (`actualizar.yml`: INA, Prefectura, ONS, informe del INA, machine learning, data.json y Excel), muestra el paso en curso, espera a que GitHub publique la app y carga los datos nuevos (3 a 6 minutos). El botón redondo de arriba sigue siendo la recarga rápida (data.json publicado + lectura directa del INA).

Necesita, una vez por equipo, una clave de GitHub de la cuenta dueña del repositorio: *fine-grained token* limitado al repositorio `Altura_Barranqueras-` con permiso **Actions: Read and write** y nada más. Se guarda solo en el navegador de ese equipo (se puede borrar desde la misma tarjeta) y solo se envía a api.github.com. Quien no tenga la clave puede seguir usando la recarga rápida.

## 32. Google Flood Hub / GRRR: evaluación (17/12/2026)

`analisis/grrr_descarga.py` (corre en GitHub Actions, workflow «Descargar GRRR») baja del conjunto público Google Runoff Reanalysis & Reforecast (CC BY 4.0) el punto de Flood Hub `hybas_6120816240` (Paraná en Barranqueras/Corrientes, cuenca 2,09 millones de km²) y los puntos vecinos de Yacyretá, Paraguay e Iguazú: reanálisis diario 1980–2023 y pronósticos pasados 2016–06/2023 a 0–7 días. `analisis/grrr_evaluacion.py` y `analisis/grrr_m5.py` los comparan con la base (resultados en `analisis/grrr/`).

- Reanálisis vs. medido: caudal total en Barranqueras sesgo +6 %, NSE 0,50; Yacyretá NSE 0,48; Paraguay sesgo −11 %, NSE 0,29; Iguazú NSE 0,70. Sirve para tendencias, no para alturas absolutas (error medio 0,56 m al pasar su caudal a altura).
- Pronóstico de altura 2019–2023 (error medio absoluto): a 1 día M5 0,05 m, GRRR 0,09 m, persistencia 0,09 m; a 3 días 0,09 / 0,22 / 0,22; a 5 días 0,20 / 0,28 / 0,29; a 7 días 0,33 / 0,32 / 0,35. GRRR solo apenas mejora la persistencia; M5 es bastante mejor hasta 5 días.
- Usado como tendencia dentro de M5: con la tendencia GRRR de Yacyretá, el error a 6–7 días baja de 0,27–0,33 m a 0,25–0,30 m; Paraguay e Iguazú no cambian nada.
- Umbrales de Flood Hub en altura (con su propia escala de caudal): Advertencia ≈ 7,9 m, Peligro ≈ 8,9 m, Extrema ≈ 9,8 m (aproximado, ±0,5 m).
- Para usarlo en tiempo real hace falta la API de Flood Forecasting (lista de espera + clave de Google Cloud).

### Alturas cargadas a mano (19/12/2026)

`datos/alturas_manuales.csv` (fecha, columna, altura, fuente, nota) permite cargar una altura leída en otra fuente, por ejemplo la página de Prefectura, cuando el INA todavía no la publicó y Prefectura no responde desde GitHub. La actualización la agrega solo si la base no tiene ese día, con origen «manual» en la tabla `origen`; si después llega el dato oficial de ese día, queda el oficial.

## 33. Revisión de fuentes cada 2 horas, TabProno del INA y Prefectura desde la PC (19/12/2026)

**Cada 2 horas** (minuto 17) el workflow `actualizar.yml` corre `servidor/revisar_fuentes.py`, que en pocos segundos mira la última fecha de las series del INA (Barranqueras, Corrientes, Yacyretá, Paraguay, Iguazú y la última lectura de escala de Barranqueras), la emisión del pronóstico oficial del INA, el último TabProno e Informe hidrométrico publicados en ina.gov.ar/alerta y las alturas cargadas a mano. Si algo cambió respecto de `datos/estado_fuentes.json`, corre la actualización completa y publica la app; si no, termina ahí. A las 11:37 y 18:07, por pedido o por cambios en el código, la actualización completa corre siempre.

**TabProno** (`servidor/ina_tabprono.py`): el «Pronóstico Hidrométrico, río Paraná tramo Argentino» del INA (`ina.gov.ar/archivos/alerta/TabProno<AAAAMMDD>.pdf`) trae la tabla como imagen. Se rasteriza (pdftoppm), se ubica la grilla por sus líneas y se lee celda por celda con tesseract. Cada fila se valida contra los niveles de alerta y evacuación de la propia tabla y mínimo ≤ central ≤ máximo; las filas que no cierran no se usan. Guarda el pronóstico a ~4 y ~11 días (mínimo, central, máximo) de las 8 estaciones en la tabla `tabprono`, el de Barranqueras y Corrientes también en `pronostico_ina` (puntos INA de la app), y la altura de las 0 h si la base no tiene ese día. Probado con el TabProno del 18/12/2026: las 8 filas y las 3 fechas leídas sin errores.

**Prefectura**: la página no responde desde los servidores de GitHub (Estados Unidos): la conexión no se establece, también por IPv4, IPv6, http y a través de un intermediario; es un bloqueo del sitio a conexiones del exterior. Se lee desde la PC: `servidor/pna_a_github.bat` lee Prefectura y agrega las alturas nuevas a `datos/alturas_manuales.csv` del repositorio por la API de GitHub; la revisión de cada 2 horas las incorpora (solo completan días que el INA todavía no publicó).
Para activarlo en la PC: 1) crear una clave fine-grained de GitHub solo para el repositorio `Altura_Barranqueras-` con permiso **Contents: Read and write**; 2) guardarla en `servidor\clave_github.txt` (no se sube a GitHub); 3) ejecutar una vez `servidor\programar_pna_cada_2_horas.bat`, que crea la tarea de Windows cada 2 horas. El resultado queda en `servidor\pna_a_github.log`. La PC tiene que estar encendida.

## 34. Parte hidrométrico y flyer (19/12/2026)

La app tiene una pestaña **Parte** (menú Hoy · Simular · Parte · Info) con todo referido al puerto Barranqueras (escala de Prefectura, alerta 6,00 m, evacuación 6,50 m): estado y altura del día con su variación, alturas observadas de los últimos 8 días con su fuente, pronóstico oficial del INA (incluye el TabProno), proyección diaria del modelo M5 a 10 días con su rango y el machine learning, alturas aguas arriba (Corrientes, Itá Ibaté, Ituzaingó, Puerto Pilcomayo, Formosa), recomendaciones según el nivel y los teléfonos de emergencia.

El **flyer** 9:16 (`docs/parte.png`, botón «Compartir flyer») lo genera `servidor/parte_hidrometrico.py` en cada actualización, con el diseño de los partes de alertas de la Municipalidad de Resistencia (tipografía Nunito, verde municipal, bloque de teléfonos ResiBot y Defensa Civil y pie con el logo; recursos en `servidor/assets_muni/`). El encabezado cambia de color según el nivel: verde normal, amarillo vigilancia (a menos de 0,50 m de la alerta o alerta prevista en 3 días), naranja alerta (≥ 6,00 m o evacuación prevista en 3 días) y rojo evacuación (≥ 6,50 m). Las recomendaciones de evacuación se muestran solo en nivel rojo y remiten a las indicaciones de Defensa Civil.

### Flyer: gráficos y referencias (19/12/2026)

«Últimos días» y «Pronóstico» comparten la misma escala vertical, con las líneas de alerta (6,00 m) y evacuación (6,50 m) y la línea punteada del récord de 1983. Colores por nivel: verde normal (< 5,50 m), amarillo vigilancia (5,50–6,00), naranja alerta (6,00–6,50) y rojo evacuación (≥ 6,50); el pronóstico usa los mismos colores en tono claro. Cada día del pronóstico tiene la barra del valor central del modelo M5, la línea vertical con el rango probable (P5–P95, el 90 % de los casos) y, si hay, el rombo del INA con su mínimo y máximo. Crecidas históricas de referencia en la escala de Barranqueras: 1983 8,60 m, 1905 8,57 m, 1992 8,25 m, 1998 8,17 m (APA Chaco; el récord de 1983 también en CONICET) y 2016 7,31 m (mayor registro de la base desde 2000). La pestaña Parte de la app las muestra con la diferencia respecto de la altura del día.

### Dos flyers (19/12/2026)

- `docs/parte.png`, **técnico**: altura del día, últimos 7 días y pronóstico a 10 días (modelo M5 con su rango e INA) con referencias de color, de incertidumbre y crecidas históricas, y los teléfonos. Sin recomendaciones.
- `docs/parte_simple.png`, **simplificado** para difusión: nivel del río con la variación en 24 h, el nivel de referencia (evacuación o alerta), la banda de estado, «¿Qué se espera?» (tendencia y altura aproximada del modelo dentro de 7 días, redondeada a 5 cm), la recomendación principal, las recomendaciones completas, teléfonos de emergencia y logo de la Municipalidad. El color de la tarjeta y de la banda sigue el nivel.

La pestaña Parte muestra los dos, con «Compartir» y «Descargar» para cada uno y «Compartir los dos».

El flyer simplificado sigue el diseño de las placas de la Municipalidad de Resistencia («Recomendaciones para los días de lluvia», «El Niño», «Buen Contribuyente»): encabezado gris claro con borde de nube e ícono a color, títulos en Montserrat negrita cursiva, panel verde con tarjeta blanca de bordes amarillo y celeste, íconos de línea grises con texto verde, barra blanca de Defensa Civil y logo de la Municipalidad en blanco. Montserrat (licencia SIL Open Font) está en `servidor/assets_muni/fonts/`; los íconos de casa, enchufe y calle anegada son los de la placa oficial y el resto se dibujan en el mismo estilo.

En el flyer simplificado la altura va en un recuadro del color del nivel (rojo en evacuación) y la banda de estado queda con borde de ese color. En la pestaña Parte cada flyer tiene botones de pantalla completa y compartir sobre la imagen (también se abre tocándola); en pantalla completa hay botones para compartir, descargar y cerrar.

Ajustes del 19/12/2026: los flyers solo nombran a la Municipalidad de Resistencia (sin Prefectura ni Subsecretaría en encabezados y pies; el flyer técnico mantiene el rótulo «INA» en la leyenda del pronóstico para distinguirlo del modelo). Título: «Parte del / Río Paraná / en el puerto de / Barranqueras». Recomendaciones: «zonas ribereñas, bajas o fuera de las defensas», cortar la electricidad y cerrar la garrafa o el tubo de gas, no dejar mascotas solas. Contactos: Defensa Civil (362 529 9957 y 362 516 2913, WhatsApp) y Centro de Atención Digital · ResiBot (3624 858825).

### 35. Fuente alternativa: copernicus.com.ar

`completar_copernicus()` lee https://copernicus.com.ar/rio/barranqueras (título tipo «… HOY — 7,63 m · actualizado 19/12»), respeta su robots.txt y, como las alturas manuales, solo completa días sin dato oficial del INA; descarta saltos poco creíbles. Una carga manual o de copernicus se reemplaza por una lectura más nueva del mismo día, y el dato oficial del INA siempre queda por encima. La revisión cada 2 horas también mira esta página. Resultado de la última lectura: `datos/copernicus.json`.

### 36. Caudales más recurrentes en los simuladores

Debajo de cada barra de caudal (Itaipú, Iguazú, Paraguay, Yacyretá) aparece una franja con la distribución de los últimos 3 meses (clara: 8 de cada 10 días, P10–P90; oscura: la mitad central, P25–P75; marcas: valores más frecuentes) y botones para pasar la barra al valor más frecuente, a un segundo valor frecuente si lo hay, a la mediana, o a los valores bajo (P10) y alto (P90). Los valores más frecuentes son los picos de una densidad por núcleos (ancho de Silverman) sobre los caudales diarios y se recalculan solos con cada actualización. Hay un escenario nuevo, «Más frecuentes (3 meses)», en los dos simuladores. El estudio completo está en `analisis/caudales_recurrentes.py` (resultado en `analisis/caudales_recurrentes.json`).

Los controles «Tarda en cambiar» y «Se mantiene» también muestran sus valores recurrentes de los últimos 3 meses. Un cambio sostenido son días seguidos de subida o bajada (más de 2 % el primer día y más de 1 % los siguientes) que suman más de 10 %; «tarda en cambiar» es su duración. «Se mantiene» son los días que, después de cada cambio sostenido, el caudal quedó dentro de ±5 % del valor alcanzado. Los botones ofrecen el valor más frecuente (si se repitió), la mediana, el mínimo y el máximo; si el valor supera el máximo de la barra, se usa el máximo y se aclara. El escenario «Más frecuentes (3 meses)» usa además la rampa más frecuente de cada río.

### 37. Picos y máximos en los gráficos de caudales

Los gráficos de caudales (Simular de la app y panel Yacyretá + Paraguay del simulador) marcan con un punto y su valor el pico medido de Yacyretá, Itaipú, Iguazú y Paraguay en el período elegido (15 días a 1 año) y muestran una tabla con ese pico, el máximo de la base (`D.QMAX` en `datos_api()`: mayor media diaria desde 2000; Iguazú desde 2006) y el récord histórico documentado (Yacyretá 53.000 en 1905, Itaipú 62.200 el 09/07/1983, Iguazú 46.300 el 09/06/2014, Paraguay en Pto. Pilcomayo 12.579 el 30/05/1983). Si el pico del período es el máximo de la base se aclara («el mayor desde 2000»). El simulador independiente lleva sus datos embebidos, actualizados al 21/12/2026.

### 38. Lecturas de la escala del Canal 16

En el panel «Canal 16 — nivel pronosticado (cota MOP)» se puede cargar la lectura de la escala del canal con su fecha. Se compara con la altura del Puerto Barranqueras del mismo día y muestra la diferencia (puerto − canal; positiva si el canal está más bajo), el promedio de las lecturas y botones para usar la última diferencia o el promedio como desnivel del pronóstico. Las lecturas se guardan en el navegador (`canal16_lecturas`) y aparecen en el gráfico como cuadrados naranjas pasados a cota MOP (lectura + 41,59).

Cero de la escala del Canal 16 (dato del usuario, 21/12/2026): cota 47,00 IGN = 47,34 MOP (MOP = IGN + 0,34, igual que en Barranqueras: 41,59 MOP / 41,25 IGN). El desnivel puerto − canal es la diferencia de cota del agua: lectura del canal = cota MOP − 47,34 y diferencia = (altura puerto + 41,59) − (lectura canal + 47,34). La tabla, la escala dibujada junto al gráfico y la hoja «Canal 16» del Excel usan ese cero.

### 39. Hora y fuente de la medición en los flyers

Los flyers indican el día y la hora de la medición y la fuente del dato. Para el parte se usa la primera lectura con hora antes del mediodía del último día (Prefectura vía copernicus.com.ar, que indica la hora de cada lectura, o lecturas con hora del INA), guardadas en la tabla `lecturas`. Si todavía no hay una lectura de la mañana, se usa la lectura diaria de Prefectura que publica el INA (sin hora). El dato diario del INA viene con hora 00:00 y no se toma como hora de medición.

### 40. Lecturas de la escala del Canal 16 en el lugar

`datos/canal16_escala.csv` guarda cada lectura de la escala del Canal 16 (fecha, hora aproximada de la foto, altura ya referida a la escala del puerto de Barranqueras con cero en 41,43 IGN / 41,80 MOP, cota IGN, cero del tramo leído y lectura del tramo). La escala tiene dos tramos de 1 m superpuestos: el inferior con cero en 47,00 IGN y el superior con cero en 48,00 IGN. `generar_datos.py` agrega `canal16` a data.json con la altura del puerto a la hora más cercana (±8 h, lecturas con hora) o la del día. En la app, el panel del Canal 16 muestra el gráfico de las lecturas junto a la altura del puerto y una tabla con la diferencia y el cambio entre lecturas llevado a 12 y 24 horas.

Horarios: además de las corridas completas de las 11:37 y 18:07 y la revisión cada 2 horas, hay dos corridas completas a la mañana (07:23 y 08:53, hora argentina) para que el parte y los flyers salgan con la primera lectura del día aunque GitHub atrase o saltee alguna programación.

### 41. Caudal alto «para la época» y más represas brasileñas (dic-2026)
- **Percentil de la época** (`percentil_epoca` en `servidor_barranqueras.py`): cada señal aguas arriba se ubica entre todos los registros de los años anteriores en la misma época del año (±15 días). Se publica en `senales[].epoca` = {p90, max, pct, alto, n, anios}. «Alto» = el dato iguala o supera el P90 de la época; «récord» = supera el máximo registrado para la época. Idea tomada de «Monitoreo de crecidas del Litoral» (D. Calderón), que marca las represas que liberan caudales dentro del 10 % más alto del mes.
- Se muestra en la tabla «Señales aguas arriba» de la app (columna Época y línea «Altos para la época») y del servidor/simulador (columna «Para la época del año»).
- **Represas ONS agregadas** (`SERIES_ONS`, caudal defluente): São Simão (Paranaíba), Água Vermelha (Grande), Ilha Solteira (Paraná), Três Irmãos (Tietê), Capivara y Rosana (Paranapanema), Segredo y Salto Santiago (Iguazú alto). Salto Caxias se suma a la tabla de señales. G. B. Munhoz (Foz do Areia) ya no figura en el archivo ONS 2026, por eso no se incluye.
- Los nombres ONS se comparan sin acentos (`sin_acentos`). Si una columna ONS no tiene datos, `descargar_ons` baja la historia desde 2000 (una sola vez).
- Los retardos de las represas nuevas (≈6,5 a ≈12 d) son **estimados por distancia**, no calibrados; no entran al modelo de pronóstico, solo a la tabla de señales.

### 42. Tránsito de la onda (red de escalas del Paraná y del Paraguay)
- `RED_ESCALAS` (23 escalas, de aguas arriba a aguas abajo): Andresito (Iguazú); Pto. Iguazú, El Dorado, Posadas, Ituzaingó, Itá Ibaté, Itatí, Paso de la Patria; Pto. Pilcomayo, Formosa, Pto. Bermejo, Isla del Cerrito (Paraguay); Corrientes, Barranqueras, Empedrado, Bella Vista, Goya, Esquina, La Paz, Hernandarias, Paraná, Santa Fe y Rosario. Son las series crudas de Prefectura en la API a5 del INA (proc 1, tabla alturas_prefe).
- `descargar_red` guarda la media diaria en la tabla `alturas_red` (la primera vez baja 400 días). `transito_onda` calcula por escala: último dato, variación 24 h / 3 d / 7 d, tendencia (±2 cm/día promedio a 3 días), pico de los últimos 45 días y estado (creciendo, bajante, en el pico, estable). Se publica en `red` del data.json.
- App, pestaña Hoy, tarjeta «Tránsito de la onda»: resumen, gráfico de variación desde el inicio del período por tramo (Paraná arriba / Paraguay / Paraná abajo) con el pico de cada escala marcado, y tabla por tramo.
- Las escalas del Paraguay en territorio paraguayo (DMH: Asunción, Pilar, Concepción…) no se actualizan desde el 01/10/2026.

### 43. Escala del lado defendido (Av. Urquiza y Arribalzaga)
- `datos/canal16_defendido.csv` (fecha, hora, cota_mop, cero_escala_mop, lectura_escala, nota): escala de 2 tramos de 1 m con cero en 46,34 MOP; se carga el pelo de agua en cota MOP.
- `generar_datos.canal16_defendido` la pasa a la escala de Barranqueras (MOP − 41,80), interpola el nivel del lado del Paraná a la hora de la lectura (o el más cercano ±24 h) y agrega la altura del puerto → `canal16_def` en data.json.
- App: línea azul en el gráfico del Canal 16 y tabla «Lado defendido» con el desnivel respecto del lado Paraná y del puerto.

### 44. Flyer «Estado del cierre del Canal 16»
- `servidor/flyer_canal16.py docs/canal16.png` (paso del workflow después del parte): flyer 1080×1920 en el estilo municipal con los niveles del lado del río Paraná y del lado defendido, el desnivel sobre la defensa (lado Paraná interpolado a la hora de la lectura del lado defendido) y su cambio, el gráfico de los últimos 5 días con el puerto Barranqueras (lecturas con hora; descarta las de hora futura), eje derecho en MOP, el bloque de teléfonos y logos (sin tabla de lecturas, a pedido). Escribe también `docs/canal16.json`.
- App, pestaña Parte: tarjeta «Estado del cierre del Canal 16» con pantalla completa, compartir y descargar.
- El workflow ahora también corre al subir `datos/canal16_escala.csv` o `datos/canal16_defendido.csv`, así cada lectura cargada regenera datos, gráficos y flyers.
- Los tres flyers (parte técnico, simplificado y cierre del Canal 16) llevan en el pie el logo de la Municipalidad y, a su derecha, el de la Subsecretaría de Asuntos Hídricos (`servidor/assets_muni/logo_subsecretaria.png`, función `logos()` de `parte_hidrometrico.py`; sobre fondo verde lleva borde blanco).
- Cotas en los flyers: todas las alturas son de la escala del puerto Barranqueras (cero 41,80 MOP = 41,43 IGN). El parte técnico y el simplificado muestran la cota MOP e IGN de la altura del día; el del Canal 16 muestra MOP e IGN de cada lado y del puerto, y el gráfico tiene dos columnas de cotas (MOP e IGN) a la derecha.
- Visor de flyers a pantalla completa: zoom con pellizco (dos dedos), doble toque (2,5×), rueda del mouse o botones − / + / ajustar (también teclas + − 0); con zoom se arrastra para moverse. Máximo 6×.

### 45. Lluvia en el gráfico del Canal 16
- `datos/lluvia_canal16.csv` (fecha, mm, fuente, nota): lluvia diaria. Carga inicial: 29/12 = 20 mm (promedio en la cuenca, dato de Sergio) y 30/12 = 28,0 mm (planilla horaria de Resistencia Aero, 11 a 16 h).
- Se dibuja en barras celestes con escala propia (mm, no es altura) en el gráfico del Canal 16 de la app (`META.lluvia_canal16`) y en el flyer del cierre. Subir el CSV dispara el workflow.
- Logo «Estación de Bombeo · Canal 16» (`servidor/logo_estacion_bombeo.py` → `servidor/assets_muni/logo_estacion_bombeo.png`, 2640×880, transparente): mismo esquema que el logo de la Subsecretaría (píldora verde, emblema blanco con anillo abierto, trazo verde y azul). El emblema esquematiza la estación de la obra: ciudad y canal del lado defendido, terraplén de la defensa y bomba axial inclinada con motor y descarga al río Paraná. Va arriba a la derecha del flyer del cierre, con borde blanco.
- Flyer del cierre: los valores medidos (lado Paraná, lado defendido y desnivel) van debajo del gráfico, en un recuadro del color del nivel del Paraná en el puerto Barranqueras: verde normal (< 5,50 m), amarillo vigilancia (5,50–6,00), naranja alerta (6,00–6,50), rojo evacuación (≥ 6,50), con el nombre del nivel.
- Encabezado del flyer del cierre al estilo de los flyers municipales de recomendaciones: banda verde con esquina inferior redondeada, línea chica «ESTADO DEL CIERRE», título grande «CANAL 16 / AV. ARRIBÁLZAGA» en Montserrat blanca y, a la derecha, la ilustración de la estación de bombeo (`assets_muni/emblema_estacion_bombeo.png`, que genera `logo_estacion_bombeo.py`).
- Emblema de la estación (dic-2026, a pedido): casa simple al costado del canal, agua celeste en el canal y en el río, bomba (columna, cabezal, motor y descarga) en rojo. Textos: «Av. Lynch Arribálzaga».

### 46. Dos métodos más de aprendizaje automático: Neural y Árboles (ene-2027)
- `ml/modelos_neural_arboles.py`: pronóstico de la altura en Barranqueras a 1–7 días con las mismas variables que LightGBM (`ml_iter2.features2`: alturas aguas arriba, caudales y sus variaciones, incremento de la ecuación física con caudales medidos). Aprenden el cambio de altura a h días.
  - **Neural**: ensamble de 5 redes neuronales (perceptrón multicapa de scikit-learn, entradas estandarizadas, parada temprana).
  - **Árboles**: bosque de árboles de decisión, promedio de Random Forest y Extra Trees (árboles independientes promediados; distinto del boosting de LightGBM).
  - Hiperparámetros elegidos solo con 2016–2018 (entrenando 2006–2015). Bandas del 90 %: cuantiles 5 y 95 % del error de validación por horizonte.
- Validación walk-forward 2019–2026 (RMSE en cm; `ml/resultados/C_neural_arboles_RMSE.csv`):

| Días | LightGBM | Neural | Árboles | Promedio de los 3 | Persistencia |
|---|---|---|---|---|---|
| 1 | 7 | 7 | 8 | 7 | 15 |
| 2 | 10 | 10 | 10 | 9 | 26 |
| 3 | 12 | 13 | 12 | 11 | 33 |
| 4 | 17 | 18 | 18 | 17 | 39 |
| 5 | 24 | 25 | 25 | 23 | 42 |
| 6 | 30 | 31 | 30 | 29 | 45 |
| 7 | 35 | 36 | 36 | 34 | 48 |

  Los tres rinden parecido; el promedio de los tres es el mejor en todos los horizontes (1–2 cm menos). Por encima de 6 m: a 1 día Árboles 4 cm, LightGBM 5 cm, Neural 8 cm.
- Operativo: `python ml/modelos_neural_arboles.py --operativo` (≈1–3 min) después de `pronostico_operativo.py`, dentro de `correr_ml()` del servidor (también en GitHub Actions). Escribe `ml/resultados/pronostico_neural_arboles.json`; `datos_api` lo publica como `NN` y `ARB` si se emitió con la última altura. Para revalidar: `--validar` (≈20 min).
- App: curvas «Neural» y «Árboles» en el gráfico «Próximos días», columnas en la tabla de días y tarjeta «Métodos de aprendizaje automático» con la tabla de errores.

### 47. Otras familias de aprendizaje automático, híbrido físico y promedio de todos (ene-2027)
- `ml/modelos_familias.py` agrega cinco modelos con las mismas variables y la misma validación walk-forward 2019–2026:
  - **SVR**: vectores de soporte con kernel radial (RBF), entradas estandarizadas.
  - **GPR**: proceso gaussiano (kriging temporal) con media lineal y kernel RBF anisótropo + ruido sobre 13 variables clave; últimos 3.000 días; kernel ajustado con 2006–2018. Banda nativa ±1,645 σ con factor de calibración de la validación (1,09–1,31; sin calibrar cubría 80–87 %).
  - **CatBoost**: boosting con la estación del año como variable categórica.
  - **Híbrido física + red**: incremento de la ecuación física M1b con los caudales medidos (Muskingum + curva H–Q, conserva la masa) + red neuronal sobre el residuo. No es una PINN de Saint-Venant: la física entra como modelo base, no en la función de pérdida.
  - **ANFIS**: Takagi-Sugeno de primer orden, 10 reglas (k-means, pertenencias gaussianas) sobre 8 variables, consecuentes lineales por mínimos cuadrados. Las reglas en texto van en `pronostico_familias.json` (`reglas_ANFIS_h1`).
- **Promedio de todos** (LightGBM, Neural, Árboles, SVR, GPR, CatBoost, Híbrido, ANFIS): banda del 90 % con los cuantiles 5–95 % de su error de validación.
- RMSE walk-forward 2019–2026 en cm (`ml/resultados/D_familias_RMSE.csv`):

| Días | LightGBM | Neural | Árboles | SVR | GPR | CatBoost | Híbrido | ANFIS | **Promedio** | Persistencia |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 7 | 7 | 8 | 9 | 9 | 7 | 8 | 9 | **7** | 15 |
| 2 | 10 | 10 | 10 | 12 | 12 | 10 | 10 | 14 | **9** | 26 |
| 3 | 12 | 13 | 12 | 15 | 15 | 12 | 12 | 15 | **11** | 33 |
| 4 | 17 | 18 | 18 | 22 | 20 | 17 | 18 | 20 | **17** | 39 |
| 5 | 24 | 25 | 25 | 29 | 27 | 24 | 25 | 27 | **23** | 42 |
| 6 | 30 | 31 | 30 | 36 | 34 | 31 | 31 | 33 | **29** | 45 |
| 7 | 35 | 36 | 36 | 42 | 40 | 36 | 37 | 38 | **35** | 48 |

  El promedio es el mejor o empata en todos los horizontes. Por encima de 6 m rinden mejor los de boosting (CatBoost 4–20 cm a 1–5 días) y Árboles a 1 día (4 cm); SVR y GPR son los más débiles en aguas altas.
- Operativo: `--operativo` (≈1,5 min) en `correr_ml()` después de LightGBM y Neural/Árboles. `datos_api` publica `FAM` (cada modelo) y `PROM` (promedio, con n modelos). `catboost` se agregó a `servidor/requirements.txt`.
- App: tarjeta «Comparación de modelos de aprendizaje automático» (gráfico con los 8 modelos, el promedio en línea gruesa, banda del GPR, leyenda que oculta o muestra cada modelo, tabla por día y explicación de cada modelo) y la tabla de errores con todos.
