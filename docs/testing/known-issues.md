# 已知问题

本文件由 `python scripts/redeploy_verify.py` 在 2026-11-22T13:32:24Z 生成。这里只列出该次结果中不是 PASS 的项。

| defect_id | severity | status | name | owner |
| --- | --- | --- | --- | --- |
| DEF-003 | blocker | FAIL | Python 运行时 | 成员1 张钊；当前运行环境也需要安装 3.11 |
| DEF-004 | blocker | FAIL | Node.js 运行时 | 成员1 张钊；当前运行环境也需要安装 Node.js 20 |
| DEF-005 | blocker | FAIL | 后端启动入口 | 成员4 潘阔 |
| DEF-006 | blocker | FAIL | 前端启动入口 | 成员5 王健宇 |
| DEF-007 | blocker | FAIL | 后端依赖清单 | 成员4 潘阔 |
| DEF-009 | major | FAIL | Python 版本文件 | 成员1 张钊 |
| DEF-010 | major | FAIL | Node 版本文件 | 成员1 张钊 |
| DEF-012 | blocker | FAIL | 可导入知识样本 | 成员2 宁文洁 |
| DEF-013 | blocker | FAIL | 健康检查 | 成员4 潘阔 |
| DEF-014 | major | BLOCKED | 基本性能测试 | 成员4 交付可访问 API 后，由成员6复测 |
| DEF-101 | blocker | BLOCKED | 未发布数据进入 Agent 正式查询 | 成员4 潘阔、成员3 林哈利 |
| DEF-102 | blocker | BLOCKED | Agent 直接访问数据库或绕过工具白名单 | 成员3 林哈利 |
| DEF-103 | blocker | BLOCKED | 关键事实没有来源证据却被表达为确定事实 | 成员3 林哈利 |
| DEF-104 | blocker | BLOCKED | Evidence ID 无法定位到 Source 和原文位置 | 成员3 林哈利、成员4 潘阔 |
| DEF-105 | blocker | BLOCKED | 缺失值被错误填成 0 或被模型编造 | 成员4 潘阔、成员3 林哈利 |
| DEF-106 | blocker | BLOCKED | 比较不同单位或口径却没有任何提示 | 成员4 潘阔、成员3 林哈利 |
| DEF-107 | blocker | BLOCKED | 工具失败后 Agent 仍声称调用成功 | 成员3 林哈利 |
| DEF-108 | blocker | BLOCKED | Agent 可以无限调用工具 | 成员3 林哈利 |
| DEF-109 | blocker | BLOCKED | Agent 自动发布、覆盖或删除正式知识 | 成员3 林哈利 |
| DEF-110 | blocker | BLOCKED | LLM 不可用时用固定文本冒充真实 Agent 结果 | 成员3 林哈利 |
| DEF-111 | blocker | BLOCKED | 前端显示的结果与后端真实返回不一致 | 成员5 王健宇 |
| DEF-112 | blocker | FAIL | 其他成员无法按照说明在自己的环境启动系统 | 成员1 张钊组织启动；缺入口的模块见 DEF-003 至 DEF-007 |

## DEF-003 Python 运行时

- 状态：FAIL
- 级别：blocker
- 处理人：成员1 张钊；当前运行环境也需要安装 3.11
- 预期：Python 3.11.x
- 实际：3.13.7
- 证据：C:\Users\chenny\Desktop\SEManagement-main\.venv\Scripts\python.exe
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-004 Node.js 运行时

- 状态：FAIL
- 级别：blocker
- 处理人：成员1 张钊；当前运行环境也需要安装 Node.js 20
- 预期：Node.js 20
- 实际：v22.19.0
- 证据：node --version
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-005 后端启动入口

- 状态：FAIL
- 级别：blocker
- 处理人：成员4 潘阔
- 预期：backend/app/main.py 定义 FastAPI 应用
- 实际：backend/app/main.py 没有 FastAPI( 应用
- 证据：backend/app/main.py
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-006 前端启动入口

- 状态：FAIL
- 级别：blocker
- 处理人：成员5 王健宇
- 预期：frontend/package.json 含 scripts.dev
- 实际：frontend/package.json 为空或不存在
- 证据：frontend/package.json
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-007 后端依赖清单

- 状态：FAIL
- 级别：blocker
- 处理人：成员4 潘阔
- 预期：backend/requirements.txt 是唯一后端依赖入口且非空
- 实际：backend/requirements.txt 缺失或为空
- 证据：backend/requirements.txt
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-009 Python 版本文件

- 状态：FAIL
- 级别：major
- 处理人：成员1 张钊
- 预期：仓库提交经团队验证的 .python-version，内容为 3.11.x
- 实际：.python-version 缺失
- 证据：.python-version
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-010 Node 版本文件

- 状态：FAIL
- 级别：major
- 处理人：成员1 张钊
- 预期：.nvmrc 固定主版本 20
- 实际：.nvmrc 缺失
- 证据：.nvmrc
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-012 可导入知识样本

- 状态：FAIL
- 级别：blocker
- 处理人：成员2 宁文洁
- 预期：data/ 中至少有可供导入的 JSON 或 CSV 样本；有效词条目标不少于 60
- 实际：data/ 下没有 JSON、CSV 或 JSONL 知识样本
- 证据：data/
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-013 健康检查

- 状态：FAIL
- 级别：blocker
- 处理人：成员4 潘阔
- 预期：GET /api/v1/health 返回 ok/data.status/database/llm_configured/request_id
- 实际：http://127.0.0.1:8000/api/v1/health URLError: <urlopen error timed out>
- 证据：http://127.0.0.1:8000/api/v1/health
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-014 基本性能测试

- 状态：BLOCKED
- 级别：major
- 处理人：成员4 交付可访问 API 后，由成员6复测
- 预期：顺序 20 次 GET /api/v1/health，p95 < 1000ms，单次 < 3000ms；顺序 10 次实体列表，p95 < 2000ms
- 实际：未测量。健康检查没有通过，不能把未执行写成性能通过
- 证据：http://127.0.0.1:8000/api/v1/health URLError: <urlopen error timed out>
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-101 未发布数据进入 Agent 正式查询

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员4 潘阔、成员3 林哈利
- 预期：未发布数据进入 Agent 正式查询
- 实际：API 未启动，产品侧用例没有执行
- 证据：http://127.0.0.1:8000/api/v1/health
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-102 Agent 直接访问数据库或绕过工具白名单

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员3 林哈利
- 预期：Agent 直接访问数据库或绕过工具白名单
- 实际：API 未启动，产品侧用例没有执行
- 证据：http://127.0.0.1:8000/api/v1/health
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-103 关键事实没有来源证据却被表达为确定事实

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员3 林哈利
- 预期：关键事实没有来源证据却被表达为确定事实
- 实际：API 未启动，产品侧用例没有执行
- 证据：http://127.0.0.1:8000/api/v1/health
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-104 Evidence ID 无法定位到 Source 和原文位置

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员3 林哈利、成员4 潘阔
- 预期：Evidence ID 无法定位到 Source 和原文位置
- 实际：API 未启动，产品侧用例没有执行
- 证据：http://127.0.0.1:8000/api/v1/health
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-105 缺失值被错误填成 0 或被模型编造

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员4 潘阔、成员3 林哈利
- 预期：缺失值被错误填成 0 或被模型编造
- 实际：API 未启动，产品侧用例没有执行
- 证据：http://127.0.0.1:8000/api/v1/health
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-106 比较不同单位或口径却没有任何提示

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员4 潘阔、成员3 林哈利
- 预期：比较不同单位或口径却没有任何提示
- 实际：API 未启动，产品侧用例没有执行
- 证据：http://127.0.0.1:8000/api/v1/health
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-107 工具失败后 Agent 仍声称调用成功

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员3 林哈利
- 预期：工具失败后 Agent 仍声称调用成功
- 实际：API 未启动，产品侧用例没有执行
- 证据：http://127.0.0.1:8000/api/v1/health
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-108 Agent 可以无限调用工具

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员3 林哈利
- 预期：Agent 可以无限调用工具
- 实际：API 未启动，产品侧用例没有执行
- 证据：http://127.0.0.1:8000/api/v1/health
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-109 Agent 自动发布、覆盖或删除正式知识

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员3 林哈利
- 预期：Agent 自动发布、覆盖或删除正式知识
- 实际：API 未启动，产品侧用例没有执行
- 证据：http://127.0.0.1:8000/api/v1/health
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-110 LLM 不可用时用固定文本冒充真实 Agent 结果

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员3 林哈利
- 预期：LLM 不可用时用固定文本冒充真实 Agent 结果
- 实际：API 未启动，产品侧用例没有执行
- 证据：http://127.0.0.1:8000/api/v1/health
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-111 前端显示的结果与后端真实返回不一致

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员5 王健宇
- 预期：前端显示的结果与后端真实返回不一致
- 实际：API 未启动，产品侧用例没有执行
- 证据：http://127.0.0.1:8000/api/v1/health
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
