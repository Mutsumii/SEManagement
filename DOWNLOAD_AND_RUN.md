# 下载、安装与启动

本文说明如何把 SEManagement 下载到一台新机器，并在 Windows 上启动前后端。仓库只包含源码、测试和示例数据，不包含 `.env`、真实 API Key、SQLite 数据库、虚拟环境或 `node_modules`。

## 1. 下载仓库

仓库地址：<https://github.com/Mutsumii/SEManagement.git>

### 方式 A：使用 Git 下载完整仓库

```powershell
git clone -b integration https://github.com/Mutsumii/SEManagement.git
Set-Location SEManagement
```

如果需要确认下载到的是哪个提交：

```powershell
git log -1 --oneline
git status
```

仓库是私有仓库时，使用 GitHub Desktop、Git Credential Manager 或已配置的 SSH Key 完成登录。不要把个人访问令牌写进仓库文件或提交历史。

### 方式 B：下载 ZIP

1. 打开 <https://github.com/Mutsumii/SEManagement>。
2. 将分支切换到 `integration`。
3. 点击 **Code → Download ZIP**。
4. 解压后进入 `SEManagement` 目录。

ZIP 方式不包含 Git 历史；需要提交代码时应使用方式 A。

## 2. 安装运行环境

需要：

- Windows 10/11，PowerShell 5.1 或 PowerShell 7
- Python 3.11.x
- Node.js 26.x
- Git（仅下载和更新源码时需要）

确认版本：

```powershell
py -3.11 --version
node --version
npm.cmd --version
```

在仓库根目录创建 Python 虚拟环境并安装依赖：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -r tests\requirements.txt
npm.cmd --prefix frontend ci
```

`npm.cmd` 可避免部分 Windows 环境因 PowerShell 执行策略禁止运行 `npm.ps1`。

## 3. 配置模型

从示例文件创建本地配置：

```powershell
Copy-Item .env.example .env
notepad .env
```

使用 OpenAI 兼容接口时填写：

```dotenv
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=https://api.deepseek.com
LLM_API_KEY=你的真实密钥
LLM_MODEL=deepseek-chat

# 可选：启用终期 TASK-019 公网公开资料自动补查与受控自动发布闭环
RESEARCH_WEB_COLLECTION_ENABLED=true
RESEARCH_AUTO_PUBLISH_VERIFIED=true
# 可选增强检索（无密钥时默认启用官方技术文档索引/GitHub Releases/Wikipedia 官方外链/HuggingFace/arXiv 多通道发现）
# TAVILY_API_KEY=
# SEARXNG_BASE_URL=
```

`.env` 已被 `.gitignore` 排除，禁止提交。未配置模型时，系统仍可启动，知识库和确定性接口可用；研究 Agent 会明确返回 `LLM_UNAVAILABLE`，不会伪造成功结果。后端新增 `pypdf==7.4.2` 用于解析公开技术白皮书与论文 PDF，已写入 `backend/requirements.txt`。

## 4. 初始化数据库

数据库文件不会随 Git 下发。新克隆的仓库必须至少执行一次初始化。

### 4.1 只创建空数据库结构

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m app.db.init_db
Set-Location ..
```

默认数据库路径是 `data\g02.db`，初始化后只有数据库结构，没有已发布知识。

### 4.2 导入仓库自带 Dataset

仓库自带 `data\seed\poc\midterm-poc-dataset.json`。下面的命令把一个新数据库初始化为待审核状态：

```powershell
$db = Join-Path (Get-Location) "data\release.db"
.\.venv\Scripts\python.exe scripts\task016_init_release_db.py --db $db
```

该脚本会拒绝覆盖已有非空数据库。第一次使用时请选择新的数据库文件名。

导入后实体状态是 `pending_review`，不会自动发布。只有人工核对 Dataset 内容后，才可执行下面的人工确认发布命令：

```powershell
.\.venv\Scripts\python.exe scripts\task016_publish_release_db.py `
  --db $db `
  --reviewed-by "local-operator" `
  --review-note "reviewed bundled seed dataset" `
  --confirm PUBLISH_REVIEWED_SEED
```

`PUBLISH_REVIEWED_SEED` 会发布该数据库中全部待审核种子实体，不要在未核对数据时执行。

## 5. 启动后端

打开第一个 PowerShell 窗口，在仓库根目录执行：

```powershell
$env:PYTHONPATH = "backend"
$env:G02_DB_PATH = (Join-Path (Get-Location) "data\release.db")
Set-Location backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

如果使用空数据库或默认数据库，将 `G02_DB_PATH` 改成 `data\g02.db`。后端启动后，健康检查地址是 <http://127.0.0.1:8000/api/v1/health>。

## 6. 启动前端

打开第二个 PowerShell 窗口，在仓库根目录执行：

```powershell
npm.cmd --prefix frontend run dev -- --host 127.0.0.1 --port 5173
```

浏览器打开 <http://127.0.0.1:5173/>。Vite 会把 `/api` 请求代理到 `http://127.0.0.1:8000`。

只做前端 Mock 演示时：

```powershell
npm.cmd --prefix frontend run dev:mock
```

Mock 模式会明确显示为演示模式，不代表真实后端结果。

## 7. 验证系统

在另一个 PowerShell 窗口执行健康检查：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health | ConvertTo-Json -Depth 5
```

返回 `"ok": true` 且数据库状态为 `"ok"`，说明后端已启动。若 `.env` 配置正确，`llm_configured` 应为 `true`。

运行不启动服务的预检和静态验证：

```powershell
$env:PYTHONPATH = "backend"
$env:G02_DB_PATH = (Join-Path (Get-Location) "data\release.db")
.\.venv\Scripts\python.exe scripts\run_local.py --check
.\.venv\Scripts\python.exe scripts\validate_contracts.py
npm.cmd --prefix frontend run typecheck
```

## 8. 更新代码

以后获取远端更新：

```powershell
git pull --ff-only origin integration
```

依赖文件发生变化时重新执行：

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -r tests\requirements.txt
npm.cmd --prefix frontend ci
```

## 9. 常见问题

- **端口被占用**：结束占用 8000 或 5173 端口的进程，或者启动时显式改用其他端口并同步修改 `G02_API_PROXY_TARGET`。
- **无法运行 `npm` 脚本**：改用 `npm.cmd`。
- **数据库不存在或为空**：按第 4 节重新初始化，并确认 `G02_DB_PATH` 指向正确文件。
- **研究任务返回 `LLM_UNAVAILABLE`**：检查仓库根目录 `.env` 中的地址、模型名和密钥，修改后重启后端。
- **Git 被失效代理阻断**：确认本机代理已启动；或仅在单次命令中禁用代理，例如 `git -c http.proxy= -c https.proxy= pull --ff-only origin integration`。
- **仓库更新后仍使用旧代码**：确认 `git status`、当前分支和提交号，并重启后端与 Vite 开发服务器。
