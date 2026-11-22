# 本地环境

运行步骤、端口和重新部署验证都在 [deployment.md](deployment.md)。

测试工具的依赖是 `tests/requirements.txt`，其中包含契约校验所需的 `jsonschema` 和 `referencing`，以及 `pytest`。这套依赖只用来执行成员 6 的测试和门禁，不是后端业务依赖。后端业务依赖仍只以 `backend/requirements.txt` 为准。

当前如果 `python scripts/run_local.py --check` 失败，先看每一行 `DEPLOY FAIL`。缺的入口、依赖和版本文件由对应模块补齐后再启动，不要绕过检查直接宣称系统已经可运行。
