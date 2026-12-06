@echo off
rem Starts the backend API in FAKE mode (offline fake AI: free, no API key) and opens /docs.
title Clinical Trainer backend (fake AI)
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo First run: creating .venv and installing packages. This takes a few minutes...
  py -3.12 -m venv .venv 2>nul || python -m venv .venv || goto :error
  ".venv\Scripts\python.exe" -m pip install --upgrade pip || goto :error
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :error
)
rem Windows Application Control may block SQLAlchemy's compiled files: use its pure-Python version
".venv\Scripts\python.exe" -m scripts.fix_blocked_pyd

set FAKE_LLM=1
set EMBEDDER=hash
set PYDANTIC_AI_NO_BANNER=1

echo.
echo   API:   http://localhost:8000
echo   Docs:  http://localhost:8000/docs   (opens in your browser when ready)
echo   Mode:  FAKE AI (free). Close this window to stop the server.
echo.
start "" /b ".venv\Scripts\python.exe" -m scripts.open_when_ready http://127.0.0.1:8000
".venv\Scripts\python.exe" -m uvicorn app.backend.main:app --host 127.0.0.1 --port 8000
goto :eof

:error
echo.
echo Setup failed. See the messages above.
pause
exit /b 1
