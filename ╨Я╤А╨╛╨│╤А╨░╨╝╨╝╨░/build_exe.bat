@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Проверка и установка библиотек для сборки...
py -m pip install -r requirements.txt
if errorlevel 1 goto error
if not exist config.json copy config.example.json config.json >nul
echo Сборка EXE...
py -m PyInstaller --noconfirm --clean --onefile --windowed --name Calculator --collect-all mysql.connector --collect-all reportlab main.py
if errorlevel 1 goto error
copy /Y config.example.json dist\config.example.json >nul
copy /Y schema.sql dist\schema.sql >nul
if not exist dist\config.json copy config.json dist\config.json >nul
echo.
echo ГОТОВО! Папка dist создана.
echo EXE: %CD%\dist\Calculator.exe
echo В dist также находится config.json. Настройте его перед запуском.
explorer "%CD%\dist"
pause
exit /b 0
:error
echo.
echo СБОРКА НЕ УДАЛАСЬ. Прочитайте сообщение об ошибке выше и отправьте его мне.
pause
exit /b 1
