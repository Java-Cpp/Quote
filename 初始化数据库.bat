@echo off
setlocal
echo.
echo ==========================================
echo   初始化数据库（含 pgvector 历史向量）
echo ==========================================
cd /d "%~dp0backend"
python -m app.seed
if errorlevel 1 goto failed
python -m alembic upgrade head
if errorlevel 1 goto failed
python -m app.backfill_historical_vectors
if errorlevel 1 goto failed
echo.
echo 初始化完成！
echo 演示账号: admin/admin123, buyer/buyer123, cost/cost123
echo.
pause
exit /b 0

:failed
echo.
echo 初始化失败，请检查 PostgreSQL pgvector 扩展和上方错误信息。
pause
exit /b 1
