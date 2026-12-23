@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Mil boyutlandırma arayüzü

set "PY=python"
where python >nul 2>nul
if errorlevel 1 set "PY=py -3"

%PY% -c "import importlib.util as u, sys; sys.exit(u.find_spec('streamlit') is None)" >nul 2>nul
if errorlevel 1 (
    echo Python ya da Streamlit bulunamadı.
    echo Kurulum: python -m pip install -r requirements-app.txt
    pause
    exit /b 1
)

echo Arayüz tarayıcıda açılıyor. Kapatmak için bu pencereyi kapatın.
%PY% -m streamlit run app.py --server.address localhost %*
if errorlevel 1 pause
