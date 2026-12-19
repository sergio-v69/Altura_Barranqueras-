@echo off
rem Crea en el Programador de tareas de Windows la tarea "Barranqueras - Prefectura a GitHub", cada 2 horas.
rem Para borrarla: schtasks /delete /tn "Barranqueras - Prefectura a GitHub" /f
schtasks /create /tn "Barranqueras - Prefectura a GitHub" /sc hourly /mo 2 /st 07:05 /tr "\"%~dp0pna_a_github.bat\"" /f
if errorlevel 1 (echo No se pudo crear la tarea.) else (echo Tarea creada: cada 2 horas desde las 07:05.)
pause
