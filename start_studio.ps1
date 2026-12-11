# 一键启动《虚无回廊》总导演导播台（统一端口 http://127.0.0.1:8000）
$ErrorActionPreference = "Stop"
Write-Host "Starting Project: Void Corridor (虚无回廊) Director Studio on http://127.0.0.1:8000 ..." -ForegroundColor Magenta
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
