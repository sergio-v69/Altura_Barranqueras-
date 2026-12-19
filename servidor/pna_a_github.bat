@echo off
rem Lee la pagina de alturas de Prefectura en esta PC y manda las alturas nuevas a GitHub (datos/alturas_manuales.csv).
rem La revision de cada 2 horas en GitHub las incorpora y actualiza la app. Resultado en pna_a_github.log.
rem Necesita servidor\clave_github.txt (clave de GitHub con permiso Contents: Read and write solo para el repositorio).
setlocal
cd /d "%~dp0"
set "PY="
py -3 --version >nul 2>&1 && set "PY=py -3"
if defined PY goto ok
python --version >nul 2>&1 && set "PY=python"
if defined PY goto ok
echo No se encontro Python.
exit /b 1
:ok
%PY% servidor_barranqueras.py --pna-a-github >> pna_a_github.log 2>&1
exit /b %errorlevel%
