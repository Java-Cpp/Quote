@echo off
setlocal
echo 正在停止服务...

taskkill /F /FI "WINDOWTITLE eq Quoting-Backend*" >nul 2>nul
taskkill /F /FI "WINDOWTITLE eq Quoting-Frontend*" >nul 2>nul

for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000" ^| findstr "LISTENING"') do taskkill /F /PID %%a >nul 2>nul
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":5173" ^| findstr "LISTENING"') do taskkill /F /PID %%a >nul 2>nul

echo 服务已停止。
timeout /t 2 /nobreak >nul
