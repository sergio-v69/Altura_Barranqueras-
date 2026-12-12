@echo off
setlocal
cd /d "%~dp0"
title Simulador Barranqueras - servidor local
echo.
echo  ==============================================================
echo   Simulador de altura - Puerto Barranqueras (servidor local)
echo  ==============================================================
echo.

rem Puerto fijo del simulador (poco usado). Si alguna vez hiciera falta otro, cambiarlo solo aca.
set "PUERTO=18642"

rem Acceso directo al simulador en esta carpeta
> "Simulador Barranqueras.url" (
  echo [InternetShortcut]
  echo URL=http://127.0.0.1:%PUERTO%/
)

rem --- 1. Buscar Python (lanzador "py" o "python" en el PATH)
set "PY="
py -3 --version >nul 2>&1 && set "PY=py -3"
if defined PY goto tengo_python
python --version >nul 2>&1 && set "PY=python"
if defined PY goto tengo_python
echo  No se encontro Python en esta PC.
echo  Instalalo desde https://www.python.org/downloads/
echo  IMPORTANTE: en el instalador marca la casilla "Add python.exe to PATH".
echo  Despues volve a ejecutar este archivo.
start "" https://www.python.org/downloads/
pause
exit /b 1

:tengo_python
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)"
if errorlevel 1 goto python_viejo
for /f "delims=" %%v in ('%PY% --version') do echo  Usando %%v

rem --- 2. Bibliotecas de machine learning (opcionales)
%PY% -c "import pandas, numpy, scipy, sklearn, lightgbm" >nul 2>&1
if not errorlevel 1 goto iniciar
echo.
echo  Faltan las bibliotecas de machine learning: pandas, scikit-learn, lightgbm...
echo  Sin ellas el simulador funciona igual, pero el boton "Actualizar datos del dia"
echo  no puede recalcular el pronostico ML. M1b, M1 y Montecarlo se recalculan siempre.
choice /C SN /N /T 30 /D N /M " Instalarlas ahora? S/N - en 30 s sigue sin instalar: "
if errorlevel 2 goto iniciar
%PY% -m pip install --user -r requirements.txt
if errorlevel 1 echo  No se pudieron instalar. Se sigue sin machine learning.

:iniciar
echo.
echo  Iniciando el simulador en  http://127.0.0.1:%PUERTO%/
echo  El navegador se abre solo. Ese link es siempre el mismo: podes guardarlo en favoritos
echo  o usar el acceso directo "Simulador Barranqueras" que se crea en esta carpeta.
echo  Deja esta ventana abierta mientras uses el simulador. Para cerrarlo: Ctrl+C.
echo.
%PY% servidor_barranqueras.py --puerto %PUERTO% %*
if errorlevel 1 goto error
exit /b 0

:python_viejo
echo  Se necesita Python 3.8 o superior. Actualizalo desde https://www.python.org/downloads/
pause
exit /b 1

:error
echo.
echo  El servidor se detuvo con un error. Revisa los mensajes de arriba.
echo  Si el puerto %PUERTO% esta ocupado, cambia la linea  set "PUERTO=18642"  al principio de este archivo.
pause
exit /b 1
