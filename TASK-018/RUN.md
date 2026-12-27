# TASK-018 可复现运行、对照、验收与回滚命令清单

本文所有命令均在本机真实执行并验证通过（macOS arm64，Python 3.11.18，Node.js 26.13.1；Windows PowerShell 对应将 `.venv/bin/python` 替换为 `.\.venv\Scripts\python.exe`）。

## 1. 基线与依赖锁定

- **V0 冻结基线**：`integration` 分支提交 `23be7c6b2cd42c069ad5791487c672ce09955c1e`（与 `origin/main` 一致）。
- **生产依赖**：`backend/requirements.txt`（较 V0 新增 `pypdf==7.4.2`；不将 `langchain` / `langgraph` 写入生产依赖）。
- **评测侧隔离依赖**：仅安装在独立评测虚拟环境（如 `eval_venv`）：`langchain==1.7.1`、`langgraph==1.3.6`、`langchain-openai==1.8.11`。

## 2. 离线契约、单测与前端构建回归

```bash
cd <REPO_ROOT>
export PYTHONPATH="$(pwd)/backend"
export G02_DB_PATH="/tmp/g02-offline-$$.db"
.venv/bin/python -m app.db.init_db
.venv/bin/python scripts/validate_contracts.py
.venv/bin/python evaluation/scripts/validate_tasks.py
.venv/bin/python -m pytest backend/tests -q
.venv/bin/python -m pytest -q -m "not live"
npm --prefix frontend run build
```

实测结果：契约通过、24 题校验通过、后端 `164 passed`、根级非 live `51 passed, 3 deselected`、前端构建 `0` 错误。

## 3. 运行 TASK-018 全部 5 批真实模型配对评测

前提：仓库根目录 `.env` 已配置真实 `LLM_PROVIDER=openai_compatible`、`LLM_BASE_URL=https://api.deepseek.com`、`LLM_API_KEY=<密钥>`、`LLM_MODEL=deepseek-chat`，且已存在冻结的 60 实体种子数据库副本（`TASK-018/evidence/task018_frozen_seed.db`）。

```bash
cd <REPO_ROOT>
# 使用含 langchain==1.7.1 的隔离评测虚拟环境运行全部 5 批（或设 TASK018_BATCHES=3,4,5 仅跑指定批次）
<eval_venv>/bin/python TASK-018/eval/run_task018_live.py
```

## 4. 程序化验收检查与负测

```bash
cd <REPO_ROOT>
# 正测：全部 5 批完备且含真实推理与外部 Skill SHA-256 送达证明 -> 退出码 0
.venv/bin/python evaluation/scripts/verify_task018.py --dir TASK-018/evidence

# 负测：复制证据目录并删除 batch4_external_skill.json -> 退出码非 0（实测退出码 1）
python3 -c '
import shutil, subprocess, tempfile
from pathlib import Path
with tempfile.TemporaryDirectory() as td:
    shutil.copytree("TASK-018/evidence", Path(td)/"ev")
    (Path(td)/"ev"/"batch4_external_skill.json").unlink()
    r = subprocess.run([".venv/bin/python", "evaluation/scripts/verify_task018.py", "--dir", str(Path(td)/"ev")])
    assert r.returncode != 0
'
```

## 5. 补丁校验与回滚到 V0

```bash
# 在干净的 V0 副本上校验补丁可无冲突应用（实测退出码 0）
git apply --check TASK-018/v0_to_v1.patch

# 如需将本地工作树回滚至冻结 V0（仅在确认放弃本地未提交修改后手工执行）：
# git checkout 23be7c6b2cd42c069ad5791487c672ce09955c1e -- backend/ .env.example DOWNLOAD_AND_RUN.md README.md
# rm -f backend/app/agent/action_boundary.py backend/app/services/web_acquisition.py \
#       backend/tests/test_task018_action_boundary.py backend/tests/test_task019_web_acquisition.py
```
