# 在项目根目录已创建 .venv 时使用其中的 Python 启动 FastAPI。
# 使用前请设置 Neo4j 密码，例如：
#   $env:NEO4J_PASSWORD = '你的密码'
#   $env:NEO4J_URI = 'bolt://localhost:7687'   # 可选
#   $env:NEO4J_USER = 'neo4j'                  # 可选

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$venvPython = Join-Path $PSScriptRoot "..\..\.venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Host "未找到 .venv，将使用当前 PATH 中的 python。" -ForegroundColor Yellow
    $venvPython = "python"
}

if (-not $env:NEO4J_PASSWORD -and (Test-Path ".env.local")) {
    Write-Host "已从 .env.local 加载 Neo4j 配置（由 main.py 的 python-dotenv 读取）。" -ForegroundColor DarkGray
}
elseif (-not $env:NEO4J_PASSWORD) {
    Write-Host "提示: 可复制 .env.example 为 .env.local 并填写 NEO4J_PASSWORD，或与 Docker NEO4J_AUTH 一致。" -ForegroundColor Yellow
}

& $venvPython -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
