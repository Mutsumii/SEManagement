# 已知问题

> 历史快照：以下记录来自 2026-11-29；其中 Node.js 20 相关项不再代表当前门禁。当前启动预检已使用 Node.js 26。

本文件由 `python scripts/redeploy_verify.py` 在 2026-11-29T13:24:53Z 生成。这里只列出该次结果中不是 PASS 的项。

| defect_id | severity | status | name | owner |
| --- | --- | --- | --- | --- |
| DEF-004 | blocker | FAIL | Node.js 运行时 | 成员1 张钊；当前运行环境也需要安装 Node.js 20 |
| DEF-112 | blocker | FAIL | 其他成员无法按照说明在自己的环境启动系统 | 成员1 张钊组织启动；缺入口的模块见 DEF-003 至 DEF-007 |

## DEF-004 Node.js 运行时

- 状态：FAIL
- 级别：blocker
- 处理人：成员1 张钊；当前运行环境也需要安装 Node.js 20
- 预期：Node.js 20
- 实际：v26.13.1
- 证据：node --version
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-112 其他成员无法按照说明在自己的环境启动系统

- 状态：FAIL
- 级别：blocker
- 处理人：成员1 张钊组织启动；缺入口的模块见 DEF-003 至 DEF-007
- 预期：其他成员无法按照说明在自己的环境启动系统
- 实际：启动前检查未通过，系统不能按冻结端口启动
- 证据：scripts/run_local.py --check ; GET /api/v1/health
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。
