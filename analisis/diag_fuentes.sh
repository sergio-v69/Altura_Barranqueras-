#!/bin/bash
# Diagnóstico de acceso desde GitHub a TabProno (INA) y a la página de alturas de Prefectura. Deja todo en analisis/diag/.
mkdir -p "$(dirname "$0")/diag"; cd "$(dirname "$0")/diag"; UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
echo "== TabProno ==" > informe.txt
for i in 0 1 2 3 4 5 6; do f=$(TZ=America/Argentina/Buenos_Aires date -d "-$i day" +%Y%m%d)
  code=$(curl -s -m 60 -A "$UA" -o TabProno_$f.pdf -w "%{http_code} %{size_download}" https://www.ina.gov.ar/archivos/alerta/TabProno$f.pdf); echo "$f $code" >> informe.txt
  if [ "${code%% *}" = "200" ] && head -c 4 TabProno_$f.pdf | grep -q %PDF; then
    pdfinfo TabProno_$f.pdf >> informe.txt 2>&1; pdftotext -layout TabProno_$f.pdf TabProno_$f.txt; echo "caracteres de texto: $(wc -c < TabProno_$f.txt)" >> informe.txt
    pdftoppm -r 200 -png TabProno_$f.pdf pag_$f; for p in pag_$f*.png; do tesseract $p ${p%.png} -l spa --psm 6 >/dev/null 2>&1; done
    break
  else rm -f TabProno_$f.pdf; fi
done
curl -s -m 60 -A "$UA" https://www.ina.gov.ar/alerta/ | grep -oi 'href="[^"]*\(TabProno\|Prono\|Cuadro\)[^"]*"' | head -20 >> informe.txt
echo "== Prefectura ==" >> informe.txt
for opt in "-4" "-6" ""; do
  curl $opt -s -m 60 -A "$UA" -o pna$opt.html -w "curl $opt: %{http_code} %{size_download} B, conexión %{time_connect}s, total %{time_total}s, ip %{remote_ip}\n" https://contenidosweb.prefecturanaval.gob.ar/alturas/ >> informe.txt 2>&1 || echo "curl $opt: falló ($?)" >> informe.txt
done
curl -s -m 30 -o /dev/null -w "http (sin s): %{http_code} total %{time_total}s\n" http://contenidosweb.prefecturanaval.gob.ar/alturas/ >> informe.txt 2>&1 || echo "http: falló ($?)" >> informe.txt
getent hosts contenidosweb.prefecturanaval.gob.ar >> informe.txt 2>&1; curl -s -m 20 https://ipinfo.io/json | head -c 300 >> informe.txt
curl -s -m 60 -o pna_jina.txt -w "\nrelay r.jina.ai: %{http_code} %{size_download} B\n" "https://r.jina.ai/https://contenidosweb.prefecturanaval.gob.ar/alturas/" >> informe.txt 2>&1 || echo "relay: falló" >> informe.txt
ls -la >> informe.txt
