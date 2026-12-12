# Verificación automática — 29/10/2026 23:01

Resultado: **TODO OK** (21/21 controles)

| Control | Estado | Detalle |
|---|---|---|
| Parámetros M5/M5N en servidor/index.html | OK | coinciden con los JSON |
| Parámetros M5/M5N en simulador/simulador_barranqueras.html | OK | coinciden con los JSON |
| Parámetros M5/M5N en app_movil/docs/index.html | OK | coinciden con los JSON |
| Forma adoptada del nivel 1 (μ = 1, q0 = 0, c = 0) | OK | a = 1.371, b = 4.516, K = 3.34 d |
| Parámetros dentro de rangos físicos | OK | K Yacyretá→Barranqueras, pendiente y λ razonables |
| RMSE walk-forward M5c reproducible | OK | 0.430 m (publicado 0.430) |
| RMSE walk-forward M5n1 reproducible | OK | 0.293 m (publicado 0.293) |
| RMSE walk-forward M1b reproducible | OK | 0.465 m (publicado 0.465) |
| Bandas P5–P95 crecen con el horizonte y son angostas a 1 día | OK | ancho 1 d 0.25 m, 7 d 1.66 m |
| M5 supera a la persistencia hasta 6 días | OK | 1 d 8/15 cm; 3 d 14/33 cm; 6 d 41/45 cm; 7 d 50/48 cm |
| Serie integrada sin fechas repetidas | OK | 9773 días |
| Alturas en rango físico | OK | mín 0.03, máx 7.31 m |
| Caudales sin valores negativos | OK | ninguno |
| Lecturas aisladas de un día detectadas y descartadas | OK | 3 casos |
| El informe usa los parámetros y errores vigentes | OK | a, b y RMSE presentes; sin valores de la versión anterior |
| Servidor: lectura del Reporte diario e Informe hidrométrico | OK | 7 dato(s) agregados; Informe: tabla leída con Tesseract |
| Servidor: /api/data sin valores inválidos | OK | última altura 2026-10-06 |
| Excel de pronósticos (historial día por día) | OK | 28 valores del día, 8 días reconstruidos; 9 emisiones, 254 pronósticos diarios |
| Sin errores JS: simulador/simulador_barranqueras.html | OK | sin errores ni NaN |
| Sin errores JS: app_movil/docs/index.html | OK | sin errores ni NaN |
| Alerta aguas arriba: JS = Python y escala con los caudales | OK | niveles hoy 0 → esc_vigilancia 2 → esc_alerta 3 → esc_evacuacion 3 |
