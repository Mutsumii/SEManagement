# 本地启动与重新部署

冻结地址：

- 后端 `http://127.0.0.1:8000`
- 前端 `http://127.0.0.1:5173`
- 数据库文件 `data/g02.db`，运行时文件不提交
- 模型配置只放在仓库根目录的 `.env`，由 `.env.example` 复制

Python 基线是 3.11.x，Node.js 基线是 26 LTS。仓库已验证的版本文件为 `.python-version`（3.11.18）和 `.nvmrc`（26）。
启动前先在同一个 PowerShell 中执行 `node --version`，输出必须是 `v26.x`；如果系统默认是其他主版本，先切换到 Node 26 再运行前端和发布门禁。

## 第一次准备

```text
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r backend\requirements.txt -r tests\requirements.txt
copy .env.example .env
npm --prefix frontend ci
```

`.env` 里的 `LLM_API_KEY` 只在本地填写。后端和直接调用 Agent 模块时都会自动加载仓库根目录 `.env`，已有的进程环境变量不会被覆盖。超时保持 60、10 和 180 秒，自动重试保持 1 次。

OpenAI 兼容服务的配置示例：

```dotenv
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=你的本地密钥
LLM_MODEL=你的模型名称
```

`LLM_BASE_URL` 可以填写 `/v1` 这样的基础地址，也可以填写完整的 `/chat/completions` 地址。修改后重启后端。

后端与测试依赖必须安装到同一个 Python 3.11 虚拟环境。前端依赖以 `frontend/package-lock.json` 为准。

## 启动前检查

```text
.venv\Scripts\python scripts\run_local.py --check
```

输出 `PREFLIGHT PASS` 才可以启动。输出 `DEPLOY FAIL` 时，退出码是 2，进程不会被拉起。Windows 也可以执行 `scripts\run_local.ps1 --check`，Unix 执行 `sh scripts/run_local.sh --check`。

## 启动

```text
.venv\Scripts\python scripts\run_local.py
```

脚本会启动：

- `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`，工作目录是 `backend/`
- `npm run dev -- --host 127.0.0.1 --port 5173`，工作目录是 `frontend/`

记下两个 PID。停止时结束这两个进程。

## 重新部署验证

1. 结束上一轮后端和前端进程。
2. 不删除源码。只有准备重建知识库时才删除本地 `data/g02.db`。
3. 重新执行启动前检查和启动命令。
4. 执行：

```text
.venv\Scripts\python scripts\redeploy_verify.py --junit evaluation\results\pytest-junit.xml
```

命令会重跑契约校验、任务集校验、环境检查和 `GET /api/v1/health`。API 可用时继续测量基本性能。结果写入：

- `evaluation/results/release-gate.json`
- `docs/testing/test-report.md`
- `docs/testing/known-issues.md`

输出 `RELEASE READY` 且退出码为 0，才表示这次部署可以进入验收。输出 `RELEASE NOT READY` 时退出码为 1，报告里的 FAIL 和 BLOCKED 就是没有通过的项。

## 固定任务实跑

```text
.venv\Scripts\python evaluation\scripts\run_agent_tasks.py --live
```

不加 `--live` 时只检查任务文件，每条状态都是 `NOT_RUN`。实跑结果写入 `evaluation/results/agent-live.json`，之后再跑一次发布门禁，十二条阻塞项才会读取这些结果。
