@echo off
rem Atualiza o DictFlow: baixa a versao nova do GitHub e instala dependencias.
cd /d "%~dp0\.."
git pull --ff-only || (echo Falhou. Se mexeu em arquivos do codigo, guarde suas mudancas e tente de novo. & pause & exit /b 1)
python -m pip install -q -r dictation\requirements.txt
echo Atualizado. Feche e abra o DictFlow (stop.bat e start_silent.vbs).
pause
