# 测试

成员 6 的跨模块测试在这个目录。模块内部的单测仍由各模块放在自己的代码旁；v1.3 里的 `backend/tests` 留给后端实现，本仓库目前的测试入口是根目录 `tests/`。

```text
python -m pytest
python scripts/redeploy_verify.py
```

说明见 `docs/testing/test-plan.md`。实时接口没有启动时，带 `live` 标记的用例会跳过，并在报告中记为 BLOCKED。
