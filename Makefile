install:
	uv sync

build:
	uv build

dev:
	powershell "$$logDir = Join-Path $$env:USERPROFILE '.mini-opencode\logs\langstudio'; if (!(Test-Path $$logDir)) { New-Item -ItemType Directory -Path $$logDir | Out-Null }; $$timestamp = Get-Date -Format 'yyyyMMdd_HHmmss'; $$logFile = Join-Path $$logDir \"langgraph_$$timestamp.log\"; uvx --refresh --from 'langgraph-cli[inmem]' --with-editable . --python 3.12 langgraph dev --no-browser --allow-blocking 2>&1 | Tee-Object $$logFile"

# --- Web Mode (FastAPI + Next.js) ---

api:
	uv run python -m uvicorn mini_opencode.server.main:app --host 0.0.0.0 --port 8000 --reload

web:
	cd frontend && npm run dev

web-install:
	cd frontend && npm install

web-build:
	cd frontend && npm run build
