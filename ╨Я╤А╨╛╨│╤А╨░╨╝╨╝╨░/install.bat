@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Установка зависимостей...
py -m pip install --upgrade pip
if errorlevel 1 goto error
py -m pip install -r requirements.txt
if errorlevel 1 goto error
echo.
echo Готово. Теперь запустите build_exe.bat для создания EXE.
pause
exit /b 0
:error
echo.
echo Ошибка установки. Проверьте, что установлен Python и доступен Интернет.
pause
exit /b 1
