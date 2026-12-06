@echo off
rem Regenerates openapi.json and api-types.ts from the backend code. Run after any API change.
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (set PY=.venv\Scripts\python.exe) else (set PY=python)
%PY% -m scripts.export_openapi || goto :error
cd frontend-contract
if not exist node_modules call npm install --no-audit --no-fund || goto :error
call npm run generate || goto :error
echo.
echo Done: frontend-contract\api-types.ts
pause
exit /b 0
:error
echo Failed.
pause
exit /b 1
