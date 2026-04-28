install:
	uv sync

build:
	uv build

dev:
	powershell "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; $$env:PYTHONIOENCODING='utf-8'; $$env:PYTHONWARNINGS='ignore'; $$env:LANGCHAIN_TRACING_V2='false'; $$logDir = Join-Path $$env:USERPROFILE '.mini-opencode\logs\langstudio'; if (!(Test-Path $$logDir)) { New-Item -ItemType Directory -Path $$logDir | Out-Null }; $$timestamp = Get-Date -Format 'yyyyMMdd_HHmmss'; $$logFile = Join-Path $$logDir \"langgraph_$$timestamp.log\"; uvx --refresh --from 'langgraph-cli[inmem]' --with-editable . --python 3.12 python -m mini_opencode._run_dev 2>&1 | Tee-Object $$logFile"

dev-workflow:
	powershell "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; $$env:PYTHONIOENCODING='utf-8'; $$env:LANGCHAIN_TRACING_V2='false'; $$logDir = Join-Path $$env:USERPROFILE '.mini-opencode\logs\langstudio'; if (!(Test-Path $$logDir)) { New-Item -ItemType Directory -Path $$logDir | Out-Null }; $$timestamp = Get-Date -Format 'yyyyMMdd_HHmmss'; $$logFile = Join-Path $$logDir \"langgraph_workflow_$$timestamp.log\"; uvx --refresh --from 'langgraph-cli[inmem]' --with-editable . --python 3.12 python -m mini_opencode._run_dev --config langgraph_workflow.json 2>&1 | Tee-Object $$logFile"

dev-subagents:
	powershell "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; $$env:PYTHONIOENCODING='utf-8'; $$env:LANGCHAIN_TRACING_V2='false'; $$logDir = Join-Path $$env:USERPROFILE '.mini-opencode\logs\langstudio'; if (!(Test-Path $$logDir)) { New-Item -ItemType Directory -Path $$logDir | Out-Null }; $$timestamp = Get-Date -Format 'yyyyMMdd_HHmmss'; $$logFile = Join-Path $$logDir \"langgraph_subagents_$$timestamp.log\"; uvx --refresh --from 'langgraph-cli[inmem]' --with-editable . --python 3.12 python -m mini_opencode._run_dev --config langgraph_subagents.json 2>&1 | Tee-Object $$logFile"

# --- Web Mode (FastAPI + Next.js) ---

api:
	uv run python -m uvicorn mini_opencode.server.main:app --host 0.0.0.0 --port 8000 --reload

web:
	cd frontend && npm run dev

web-install:
	cd frontend && npm install

web-build:
	cd frontend && npm run build
