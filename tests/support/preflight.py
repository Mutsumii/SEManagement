"""Startup checks for the frozen local environment. These checks do not implement product features."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from tests.support.paths import REQUIRED_ENV_ASSIGNMENTS, ROOT

REQUIRED_NODE_MAJOR = "26"


def read_text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def backend_defines_app() -> bool:
    return "FastAPI(" in read_text(ROOT / "backend" / "app" / "main.py")


def frontend_status() -> tuple[bool, str]:
    path = ROOT / "frontend" / "package.json"
    if not path.exists() or path.stat().st_size == 0:
        return False, "frontend/package.json 为空或不存在"
    try:
        package = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return False, f"frontend/package.json 不是合法 JSON：{exc}"
    scripts = package.get("scripts")
    if not isinstance(scripts, dict) or "dev" not in scripts:
        return False, "frontend/package.json 缺少 scripts.dev"
    return True, "frontend/package.json 含 scripts.dev"


def python_status() -> tuple[bool, str]:
    version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    ok = sys.version_info.major == 3 and sys.version_info.minor == 11
    return ok, version


def node_status() -> tuple[bool, str]:
    node = shutil.which("node")
    if node is None:
        return False, "PATH 中没有 node"
    completed = subprocess.run(
        [node, "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    raw = (completed.stdout or completed.stderr).strip()
    major = raw.lstrip("v").split(".", 1)[0] if raw else ""
    return major == REQUIRED_NODE_MAJOR, raw or "node 没有输出版本"


def env_example_status() -> tuple[bool, str]:
    path = ROOT / ".env.example"
    text = read_text(path)
    if not text.strip():
        return False, ".env.example 缺失或为空"
    missing = [item for item in REQUIRED_ENV_ASSIGNMENTS if item not in text]
    if missing:
        return False, "缺少冻结配置：" + ", ".join(missing)
    return True, ".env.example 含冻结的模型与超时配置"


def version_file_status() -> tuple[bool, str]:
    path = ROOT / ".python-version"
    text = read_text(path).strip()
    if not text:
        return False, ".python-version 缺失"
    if not text.startswith("3.11."):
        return False, f".python-version 为 {text}，冻结基线是 3.11.x"
    return True, text


def nvmrc_status() -> tuple[bool, str]:
    path = ROOT / ".nvmrc"
    text = read_text(path).strip()
    if not text:
        return False, ".nvmrc 缺失"
    if text != REQUIRED_NODE_MAJOR and not text.startswith(f"{REQUIRED_NODE_MAJOR}."):
        return False, f".nvmrc 为 {text}，冻结主版本是 {REQUIRED_NODE_MAJOR}"
    return True, text


def requirements_status() -> tuple[bool, str]:
    path = ROOT / "backend" / "requirements.txt"
    if not path.exists() or path.stat().st_size == 0:
        return False, "backend/requirements.txt 缺失或为空"
    return True, "backend/requirements.txt 存在"


def seed_status() -> tuple[bool, str]:
    data_dir = ROOT / "data"
    found = [
        path.relative_to(ROOT).as_posix()
        for path in data_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in {".json", ".csv", ".jsonl"}
    ]
    if not found:
        return False, "data/ 下没有 JSON、CSV 或 JSONL 知识样本"
    largest_count = 0
    largest_file = None
    for relative in found:
        path = ROOT / relative
        if path.suffix.lower() != ".json":
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        entities = payload.get("entities") if isinstance(payload, dict) else None
        if isinstance(entities, list) and len(entities) > largest_count:
            largest_count = len(entities)
            largest_file = relative
    if largest_count < 60:
        return False, f"最大 Dataset 只有 {largest_count} 个实体，目标不少于 60"
    return True, f"{largest_file} 含 {largest_count} 个实体；另发现 {len(found) - 1} 个数据文件"


def readme_status() -> tuple[bool, str]:
    text = read_text(ROOT / "README.md").replace("\\", "/")
    if "docs/operations/deployment.md" not in text:
        return False, "README.md 没有指向 docs/operations/deployment.md"
    return True, "README.md 指向部署说明"


def collect_start_blockers() -> list[str]:
    """Reasons the frozen local start command must not be treated as successful."""
    blockers: list[str] = []
    python_ok, python_actual = python_status()
    if not python_ok:
        blockers.append(f"Python 运行时是 {python_actual}，冻结基线是 Python 3.11.x")
    node_ok, node_actual = node_status()
    if not node_ok:
        blockers.append(
            f"Node.js 是 {node_actual}，冻结主版本是 Node.js {REQUIRED_NODE_MAJOR}"
        )
    if not backend_defines_app():
        blockers.append("backend/app/main.py 没有 FastAPI( 应用，后端无法按 127.0.0.1:8000 启动")
    frontend_ok, frontend_actual = frontend_status()
    if not frontend_ok:
        blockers.append(frontend_actual + "，前端无法按 127.0.0.1:5173 启动")
    requirements_ok, requirements_actual = requirements_status()
    if not requirements_ok:
        blockers.append(requirements_actual)
    env_ok, env_actual = env_example_status()
    if not env_ok:
        blockers.append(env_actual)
    version_ok, version_actual = version_file_status()
    if not version_ok:
        blockers.append(version_actual)
    nvmrc_ok, nvmrc_actual = nvmrc_status()
    if not nvmrc_ok:
        blockers.append(nvmrc_actual)
    return blockers
