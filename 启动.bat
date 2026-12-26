@echo off
setlocal enabledelayedexpansion

set "PROJECT_DIR=%~dp0"
set "BACKEND_DIR=%PROJECT_DIR%backend"
set "FRONTEND_DIR=%PROJECT_DIR%frontend"

echo.
echo ==========================================
echo   [1/5] 检查环境
echo ==========================================
where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未检测到 Python，请先安装 Python 3.12+
    pause
    exit /b 1
)
where node >nul 2>nul
if errorlevel 1 (
    echo [错误] 未检测到 Node.js，请先安装 Node.js 18+
    pause
    exit /b 1
)

echo.
echo ==========================================
echo   [2/5] 检查 PostgreSQL 服务
echo ==========================================
sc query postgresql-x64-18 >nul 2>nul
if errorlevel 1 (
    echo [警告] 未检测到 PostgreSQL 服务 postgresql-x64-18
) else (
    net start postgresql-x64-18 >nul 2>nul
    echo [OK] PostgreSQL 服务已运行
)

echo.
echo ==========================================
echo   [3/5] 检查后端依赖
echo ==========================================
cd /d "%BACKEND_DIR%"
python -c "import fastapi, sqlalchemy, psycopg2, bcrypt, jose, uvicorn, OCP, pymupdf, ezdxf, rapidocr" >nul 2>nul
if errorlevel 1 (
    echo 首次运行，正在安装后端依赖...
    python -m pip install -r requirements.txt -q
)

echo.
echo ==========================================
echo   [4/5] 检查前端依赖
echo ==========================================
if not exist "%FRONTEND_DIR%\node_modules" (
    echo 首次运行，正在安装前端依赖，请稍候...
    cd /d "%FRONTEND_DIR%"
    call npm install
)

echo.
echo ==========================================
echo   [5/5] 启动服务
echo ==========================================
start "Quoting-Backend" /D "%BACKEND_DIR%" cmd /k python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
start "Quoting-Frontend" /D "%FRONTEND_DIR%" cmd /k npm run dev

echo 正在等待服务启动...
timeout /t 6 /nobreak >nul

start "" http://localhost:5173

echo.
echo ==========================================
echo   启动完成！
echo   前端地址: http://localhost:5173
echo   后端接口: http://127.0.0.1:8000/docs
echo   演示账号: buyer / buyer123
echo ==========================================
echo.
echo 两个服务窗口已打开，关闭窗口即可停止服务。
echo.
pause
