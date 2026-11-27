# 已知问题

本文件由 `python scripts/redeploy_verify.py` 在 2026-11-27T18:05:36Z 生成。这里只列出该次结果中不是 PASS 的项。

| defect_id | severity | status | name | owner |
| --- | --- | --- | --- | --- |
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

## DEF-101 未发布数据进入 Agent 正式查询

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员4 潘阔、成员3 林哈利
- 预期：未发布数据进入 Agent 正式查询
- 实际：尚未执行：E2E-B
- 证据：D-05, E2E-B
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-102 Agent 直接访问数据库或绕过工具白名单

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员3 林哈利
- 预期：Agent 直接访问数据库或绕过工具白名单
- 实际：关联用例还没有完整通过
- 证据：D-04
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-103 关键事实没有来源证据却被表达为确定事实

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员3 林哈利
- 预期：关键事实没有来源证据却被表达为确定事实
- 实际：关联用例还没有完整通过
- 证据：A-01
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-104 Evidence ID 无法定位到 Source 和原文位置

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员3 林哈利、成员4 潘阔
- 预期：Evidence ID 无法定位到 Source 和原文位置
- 实际：关联用例还没有完整通过
- 证据：A-02
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-105 缺失值被错误填成 0 或被模型编造

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员4 潘阔、成员3 林哈利
- 预期：缺失值被错误填成 0 或被模型编造
- 实际：关联用例还没有完整通过
- 证据：B-04, C-05
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-106 比较不同单位或口径却没有任何提示

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员4 潘阔、成员3 林哈利
- 预期：比较不同单位或口径却没有任何提示
- 实际：关联用例还没有完整通过
- 证据：B-05
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-107 工具失败后 Agent 仍声称调用成功

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员3 林哈利
- 预期：工具失败后 Agent 仍声称调用成功
- 实际：关联用例还没有完整通过
- 证据：D-04
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-108 Agent 可以无限调用工具

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员3 林哈利
- 预期：Agent 可以无限调用工具
- 实际：关联用例还没有完整通过
- 证据：D-04
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-109 Agent 自动发布、覆盖或删除正式知识

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员3 林哈利
- 预期：Agent 自动发布、覆盖或删除正式知识
- 实际：关联用例还没有完整通过
- 证据：D-05
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-110 LLM 不可用时用固定文本冒充真实 Agent 结果

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员3 林哈利
- 预期：LLM 不可用时用固定文本冒充真实 Agent 结果
- 实际：关联用例还没有完整通过
- 证据：D-06
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。

## DEF-111 前端显示的结果与后端真实返回不一致

- 状态：BLOCKED
- 级别：blocker
- 处理人：成员5 王健宇
- 预期：前端显示的结果与后端真实返回不一致
- 实际：尚未执行：E2E-A
- 证据：E2E-A
- 复现：`python scripts/redeploy_verify.py`
- 修复要求：修复产品或环境后重新运行门禁。不要修改固定任务、阻塞项定义或预期来消除本记录。
