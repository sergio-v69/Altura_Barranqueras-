# Auditoría del proyecto Barranqueras — estado

Archivo de estado del ciclo de revisión (se actualiza en cada vuelta). Revisores independientes:
A = ecuaciones y método, B = código (servidor, simuladores, app), C = datos y números publicados.

Vuelta 1 — 06/10/2026

## Verificado como correcto
- Métricas walk-forward 2019–2026: M5 cascada RMSE 0,433 / NSE 0,877 / sesgo −0,029; con Yacyretá medido 0,299 / 0,941 / −0,066; M1b 0,466 (A y C, recalculadas; versión anterior). Con la ecuación corregida: 0,430 / 0,878 / −0,022; con Yacyretá medido 0,293 / 0,944 / −0,057; M1b 0,465.
- Tabla de pronóstico por horizonte: reproducida con una corrida independiente; persistencia con la misma muestra; sin uso de información futura (A).
- Retardos elegidos solo con la calibración 2006–2018 (A).
- λ ≈ 1,38 del Iguazú coherente con el balance de agua: representa la cuenca intermedia no medida (A).
- Motor JS del simulador = Python (`cascada/modelo_cascada.py`) con diferencias < 1e-11 (B). Constantes M5/M5N idénticas en servidor, simulador y app (B).
- Simuladores sin errores JS ni NaN en todos los controles; actualización con páginas del INA y OCR funciona; idempotente (B).
- Tabla de crecidas, mínimos, curvas por época, equilibrio, sensibilidad, cotas MOP/IGN, números de El Niño (C).

## Hallazgos y estado
| # | Hallazgo | Sev. | Estado |
|---|---|---|---|
| B1 | Actualización programada (.bat → log cp1252) se corta al imprimir «→» | Alta | corregido: stdout/stderr en UTF-8 |
| B2 | Valor leído solo por OCR entra a la base sin control de plausibilidad | Alta | corregido: control de salto (0,15 + 0,35·días m, tope 1 m; 30 % en caudales) y fechas futuras |
| B3 | Falso «sin conexión» cuando la API falla y las páginas están al día | Media | corregido: solo falla si no hay API ni páginas |
| B4 | OCR de Windows: posible BOM en la salida | Media | corregido: decodifica utf-8-sig |
| B5 | Base vieja: el CSV exportado pierde columnas no listadas | Media | corregido: `inicializar` agrega columnas faltantes |
| B6 | `fecha_local` ignora la zona horaria | Baja | corregido: admite Z, ±hh:mm, sin zona y fecha sola |
| B7 | POST /api/actualizar sin control de origen | Baja | corregido: 403 si el Origin no es local |
| A1 | μ (Paraguay en Qt) y c (remanso) no identificables por separado; la lectura física de μ≈0 y q0 no se sostiene | Mayor | corregido: ecuación reducida (μ = 1, q0 = 0, c = 0); a = 1,371, b = 4,516 |
| A2 | q0 y a cambian mucho entre recalibraciones anuales | Mayor | corregido: con la forma reducida los parámetros son estables; RMSE con parámetros fijos 2006–2018 = 0,305 m |
| A3 | Bandas P5–P95 mal calibradas (anchas a 1–4 d, angostas a 7–14 d) | Mayor | corregido: bandas operativas P5/P95 desde los errores reales del pronóstico |
| A4 | Más allá de 6 días M5 es peor que la persistencia; el simulador lo muestra como pronóstico | Mayor | corregido: sombreado «escenario» desde el día 6 en simuladores y app |
| A5 | La ventaja a 3–4 días depende de tener Yacyretá del mismo día | Mayor | documentado (informe §8): con un día de demora en Yacyretá, 14→19 cm a 3 d y 20→29 cm a 4 d |
| A6 | Aguas altas validadas con un solo evento (22 días, nov-2023) | Mayor | corregido: validación dejando afuera 2009–10, 2014–16 y 2023–24 (209 días): RMSE 0,27–0,32 m |
| A8 | Rótulos de tiempo de viaje mezclan centroide y 50 % | Menor | corregido: rótulos al 50 % y 95 % del efecto; señales con retardos nuevos |
| A9/C | Saltos de un día en H (2008-03-03, 2011-07-16, 2020-10-07, 1990-09-14) | Menor | corregido: `despicar` en ML y en la serie integrada (3 casos) |
| C1 | Tabla de crecidas del informe omite 1929 y 1923; caudales «—» que sí existen | Media | corregido: 1929, 1923 y 2013 agregadas; caudales completos |
| C2 | Tres cifras distintas para «misma Q, más altura» (README vs informe) | Media | corregido: sensibilidad única 39/25/16 cm por 1000 m³/s |
| C3 | README §11 dice que el simulador usa M1b (desactualizado) | Media | corregido |
| C4 | Ceros de Q Corrientes: 19/08/2021–09/08/2024, no «2022–2023»; mediana 2011–26 sesgada | Media | corregido |
| C5 | Detalles: sesgo M1b, 6 vs 7 días, bandas ±0,5, rangos de lluvia ene–feb, «2024: 7,05» | Baja | corregido |

Vuelta 2 — 06/10/2026 (revisor final, independiente)

| # | Hallazgo | Sev. | Estado |
|---|---|---|---|
| R1 | Salto permitido para OCR crece sin tope si la base tiene muchos días de atraso | Media | corregido: tope 1 m |
| R2 | La app no marcaba el horizonte de escenario | Media | corregido: sombreado «escenario (>6 d)» |
| R3 | Tabla de crecidas sin 2013 (7,09 m, 04/07/2013) | Baja | corregido |
| R4 | Tabla de señales con retardos de la versión anterior | Baja | corregido: Itaipú 5,4 d, Iguazú 5,6 d, Yacyretá ef 3,9 d (50 %); Paraguay mismo día |
| R5 | Cosméticos: comentarios «remanso», aviso «2006–2026», «menos de la mitad», script viejo sin marcar | Baja | corregido (`aplicar_a_simuladores.py` ahora se niega a correr) |

Evaluador automático `verificacion/verificar_todo.py`: **19/19 OK** (ver `verificacion/ultimo_resultado.md`).

## Pendiente fuera de la auditoría
- Publicación en GitHub (falta crear el repositorio vacío `barranqueras`).

Vuelta 3 — 07/10/2026 (revisor independiente, después del gráfico de caudales aguas arriba)

| # | Hallazgo | Sev. | Estado |
|---|---|---|---|
| R6 | Yacyretá erogado del 02/10 embebido en los HTML (18.100) distinto de la base (18.300) | Media | corregido: datos embebidos tomados de la base |
| R7 | Tabla de RMSE por horizonte del README con valores de la ecuación anterior | Media | corregido desde `pronostico_RMSE_por_horizonte.csv` |
| R8 | El gráfico de caudales mezcla escenarios de dos paneles sin aclararlo | Media | corregido: la leyenda indica qué controles mueve cada línea |
| R9 | Tiempo de viaje de Yacyretá con dos convenciones (3,9 d vs «5 días») | Baja | corregido: valor interpolado y contado desde el cambio (general 3,9 d; El Niño 4,9 d) |
| R10 | ML a 7 días: 36 cm en la app, 35 cm en el resto | Baja | corregido (35 cm) |
| R11 | Pantalla completa no limitaba la altura del gráfico de caudales | Baja | corregido |

Verificado sin problemas: alineación fecha–índice de las 9 series, escala logarítmica con ceros/null, todas las series ocultas, modo oscuro, `datos_api()` sin red y con base vieja, tope del OCR, retardos de señales, sombreado de escenario en la app, parámetros y RMSE iguales en todos los archivos.

## Funcionalidad nueva — 07/10/2026: alerta temprana aguas arriba
- Alerta automática para Barranqueras a partir de Itaipú + Iguazú medidos (niveles normal / vigilancia / alerta / evacuación) con días estimados de llegada a 6,00 y 6,50 m. Ver README §21.
- Hallazgo propio durante las pruebas: el ajuste a Yacyretá medido hacía que una suba brusca de Itaipú/Iguazú quedara moderada mientras Yacyretá no respondiera. Se agregó el disparo directo por caudal combinado (sin ajuste), con tiempos de viaje para la llegada.
- Control 20 del evaluador: JS = Python y nivel creciente con los caudales. Resultado 20/20 OK.
