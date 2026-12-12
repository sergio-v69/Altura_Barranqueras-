@echo off
rem Actualiza la base de datos y el pronostico sin abrir el navegador.
rem Sirve para programarlo con el Programador de tareas de Windows (por ejemplo, todos los dias a las 12:00).
rem El resultado queda en actualizacion.log, en esta misma carpeta.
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
%PY% servidor_barranqueras.py --actualizar >> actualizacion.log 2>&1
exit /b %errorlevel%
