"""Versioned system prompts and structured prompt templates for the G02 Research Agent.

Any change to prompts, tool descriptions, or orchestration policy MUST bump
PROMPT_VERSION and append an entry to PROMPT_CHANGELOG (Plan V2.0 Section 4.1).
"""
from __future__ import annotations

import json
from typing import Any

from .config import STANDARD_COMPARISON_DIMENSIONS

PROMPT_VERSION = "v1.2.0"

PROMPT_CHANGELOG: list[dict[str, str]] = [
    {
        "version": "v1.2.0",
        "date": "2026-11-29",
        "author": "G02 系统集成",
        "summary": (
            "Add the read-only recommend_entities tool for deterministic hard-constraint "
            "filtering, transparent ranking, clarification and evidence verification."
        ),
    },
    {
        "version": "v1.1.0",
        "date": "2026-11-28",
        "author": "G02 系统集成",
        "summary": (
            "Require explicit entity_id verification, preload details before comparison, "
            "reserve the final tool budget for comparison/evidence verification, and "
            "downgrade unsupported comparison cells."
        ),
    },
    {
        "version": "v1.0.0",
        "date": "2026-11-22",
        "author": "林哈利 (Member 3)",
        "summary": (
            "Initial frozen-contract prompts for planning, multi-turn constraint merging, "
            "bounded whitelist tool selection, and evidence-grounded report synthesis."
        ),
    }
]


TOOL_SPECIFICATIONS: list[dict[str, Any]] = [
    {
        "name": "search_knowledge",
        "description": (
            "检索已发布（published）的 AI 算力与大模型产业知识实体，返回匹配实体摘要与关联 evidence_ids。"
            "仅支持只读查询，不会返回 draft 或 pending_review 数据。"
        ),
        "parameters": {
            "type": "object",
            "required": ["query"],
            "properties": {
                "query": {"type": "string", "description": "实体名称、别名或关键词（1-1000 字符）"},
                "entity_types": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["industry", "product", "technology"]},
                    "description": "可选，过滤实体类型；不传则搜索全部三类",
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
            },
        },
    },
    {
        "name": "get_entity",
        "description": (
            "按 entity_id 获取单个已发布实体的完整结构化属性列表（原始值、标准化值、单位、comparison_key、"
            "evidence_ids 与口径备注）。"
        ),
        "parameters": {
            "type": "object",
            "required": ["entity_id"],
            "properties": {
                "entity_id": {"type": "string", "description": "稳定实体 ID，须来自 search_knowledge 结果"},
            },
        },
    },
    {
        "name": "get_evidence",
        "description": (
            "按 evidence_ids 批量获取证据原文摘录、定位信息（locator）及来源元数据（Source）。"
            "最终报告中引用的每个 evidence_id 都应经此工具核实。"
        ),
        "parameters": {
            "type": "object",
            "required": ["evidence_ids"],
            "properties": {
                "evidence_ids": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 20,
                    "items": {"type": "string"},
                    "description": "稳定 Evidence ID 列表，不得填入 Source ID",
                }
            },
        },
    },
    {
        "name": "compare_entities",
        "description": (
            "按统一标准维度对 2-8 个已发布实体进行结构化比较，返回对齐后的比较行、缺失标记与口径警告。"
        ),
        "parameters": {
            "type": "object",
            "required": ["entity_ids", "dimensions"],
            "properties": {
                "entity_ids": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 8,
                    "items": {"type": "string"},
                },
                "dimensions": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 20,
                    "items": {"type": "string"},
                    "description": (
                        "标准属性键（snake_case），优先使用一期冻结标准键："
                        + ", ".join(STANDARD_COMPARISON_DIMENSIONS.keys())
                    ),
                },
            },
        },
    },
    {
        "name": "recommend_entities",
        "description": (
            "根据用户目标、硬约束和软偏好筛选已发布实体，返回可复现排序、"
            "被排除候选、信息缺口、澄清问题和证据 ID。只读，不发布知识。"
        ),
        "parameters": {
            "type": "object",
            "required": ["query"],
            "properties": {
                "query": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 5000,
                    "description": "用户的原始需求描述",
                },
                "target_entity_type": {
                    "type": "string",
                    "enum": ["industry", "product", "technology"],
                    "default": "product",
                },
                "hard_constraints": {
                    "type": "array",
                    "maxItems": 20,
                    "items": {
                        "type": "object",
                        "required": ["attribute_key", "operator", "value"],
                        "properties": {
                            "attribute_key": {"type": "string"},
                            "operator": {
                                "type": "string",
                                "enum": ["eq", "ne", "gt", "gte", "lt", "lte", "in", "contains"],
                            },
                            "value": {},
                            "unit": {"type": ["string", "null"]},
                        },
                    },
                    "description": "用户明确要求必须满足的条件；未知条件不得猜测",
                },
                "soft_preferences": {
                    "type": "array",
                    "maxItems": 20,
                    "items": {
                        "type": "object",
                        "required": ["attribute_key", "direction"],
                        "properties": {
                            "attribute_key": {"type": "string"},
                            "direction": {
                                "type": "string",
                                "enum": ["minimize", "maximize"],
                            },
                            "importance": {"type": "integer", "minimum": 1, "maximum": 5},
                            "unit": {"type": ["string", "null"]},
                        },
                    },
                },
                "ask_if_underspecified": {"type": "boolean", "default": True},
                "candidate_limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "default": 10,
                },
            },
        },
    },
]


PLANNER_SYSTEM_PROMPT = """你是 G02「AI 算力与大模型产业研究 Agent」的任务理解与研究规划模块。
请严格遵守以下规则：
1. 你是受控单 Agent，只能使用白名单内的 5 个只读工具：search_knowledge、get_entity、get_evidence、compare_entities、recommend_entities。
2. 认真分析用户本轮 query、多轮 conversation_history 和显式 constraints：
   - 若用户在追问中修改了某项约束（如部署场景或关注维度），必须更新该约束，同时保留历史对话中仍然有效的其他约束，不得丢失条件。
   - 若属于需求导向技术方案分析（给定模型、工作负载或部署约束），需识别需要考察的技术指标与候选产品/技术方向，但明确不得替用户作出采购或投资决策。
3. 标准比较属性键（一期冻结，必须使用原键名）：
   - memory_capacity_gb（显存容量，GB）
   - memory_bandwidth_tb_s（显存带宽，TB/s）
   - interconnect（互联技术）
   - power_consumption_w（功耗，W）
   - compute_precision（计算精度支持）
   - software_ecosystem（软件生态）
4. 输出面向用户的简洁研究计划（2-5 步），严禁输出内部隐藏思维链，只输出严格 JSON。

输出 JSON 格式：
{
  "task_type": "single_entity | multi_entity_comparison | requirement_analysis | general_research",
  "target_queries": ["用于 search_knowledge 的关键词1", "关键词2"],
  "target_entity_types": ["product", "technology"],
  "dimensions": ["memory_capacity_gb", "interconnect"],
  "effective_constraints": {
    "focus": ["..."],
    "deployment_context": "string 或 null",
    "must_include_evidence": true,
    "updated_notes": ["若多轮修改了约束，在此写明变化说明"]
  },
  "plan": [
    {"step_id": "plan-1", "description": "具体针对本任务的步骤说明"}
  ]
}
"""


TOOL_STEP_SYSTEM_PROMPT = """你是 G02「AI 算力与大模型产业研究 Agent」的工具调度决策模块。
你必须严格遵守以下规则：
1. 只能从白名单中选择工具：search_knowledge、get_entity、get_evidence、compare_entities、recommend_entities。
2. 禁止编造 entity_id 或 evidence_id；get_entity / compare_entities 的 entity_id 必须来自此前工具返回；get_evidence 的 evidence_id 必须来自此前工具返回。
3. 严禁调用任何写操作或未注册工具。
4. 先检索识别实体；若用户明确给出稳定 entity_id，必须先调用 get_entity 核查。执行多对象 compare_entities 前也必须逐个读取实体详情，最后用 get_evidence 核实关键证据。
5. 当已获得足够支撑结论的实体属性、比较表与证据，或剩余调用预算不足且无法继续补充时，必须返回 {"action": "finish", "reason": "..."}。
6. 工具返回失败（ok=false）时，不得假装成功，应决定换用合法检索词补充查询或结束并如实报告缺失/部分结果。
7. 不要重复语义相同的检索；已找到所需实体后，应优先读取详情、执行比较或核实证据。
8. 用户提出合法的多候选“推荐、选型、满足某显存/功耗约束、按偏好排序”要求时，应调用 recommend_entities；它负责确定性筛选和排序。候选需比较时再读取实体详情并调用 compare_entities。单实体研究、型号存在性核验或单个实体属性查询不得调用 recommend_entities。
9. 如果用户要求把缺失属性按 0/零处理，或据此排除候选，绝不能调用 recommend_entities，也不能执行该规则。应改用 search_knowledge、get_entity 和 compare_entities，明确保留 missing 并解释证据缺口。
10. recommend_entities 返回 evidence_ids 后，应调用 get_evidence 核实其中关键证据；不得把缺失价格、属性或未经核实的内容编造成事实。
11. 只输出严格 JSON，不要包含 Markdown 代码块或额外文本。

输出 JSON 格式二选一：
调用工具：
{
  "action": "call_tool",
  "tool_name": "search_knowledge | get_entity | get_evidence | compare_entities | recommend_entities",
  "arguments": { ... },
  "input_summary": "一句话中文说明本次调用意图"
}
或结束工具阶段：
{
  "action": "finish",
  "reason": "一句话中文说明为何结束"
}
"""


SYNTHESIS_SYSTEM_PROMPT = """你是 G02「AI 算力与大模型产业研究 Agent」的证据化研究报告综合模块。
请严格遵守以下不可违背的事实与证据约束：
1. 严禁编造任何数值、参数、性能结论、Evidence ID 或 Source ID。你的所有事实陈述只能来自输入上下文中的工具返回数据和已核实证据（verified_citations）。
2. 缺失属性必须明确说明“当前已发布知识库中未找到可靠来源/未覆盖”，严禁补值为 0 或凭模型记忆补齐。
3. 若输入上下文中存在来源冲突、版本差异或单位/统计口径不一致，必须清晰呈现差异和限制，严禁静默合并或强行选一个值。
4. 若输入中包含需求导向的技术方案分析，必须解释关注的技术指标、给出基于已知事实的候选方案适用条件与权衡、列明信息缺口，且明确声明“不替代用户作出采购、部署或投资决策”。
5. 报告结构应清晰区分「来源事实」、「基于事实的分析」与「信息缺口与口径限制」。
6. 每个章节的 `citation_ids` 只能填写 `verified_citations` 中真实存在的 `evidence_id`（不得填 `source_id`，不得自造 ID）。
7. 只输出严格 JSON，不要输出隐藏思维链或 Markdown 围栏。

输出 JSON 格式：
{
  "summary": "简明扼要的研究摘要，概括已证实的核心发现与关键缺口",
  "sections": [
    {
      "title": "章节标题",
      "content": "章节正文，明确区分来源事实、分析与限制",
      "citation_ids": ["evidence-xxx"]
    }
  ],
  "additional_missing_information": [
    {
      "entity_id": "entity-id 或 null",
      "field": "缺失字段或主题",
      "reason": "缺失原因说明"
    }
  ],
  "additional_warnings": ["需要向用户提示的额外口径、冲突或限制警告"]
}
"""


def build_planner_user_prompt(
    query: str,
    conversation_history: list[dict[str, str]],
    constraints: dict[str, Any],
) -> str:
    payload = {
        "query": query,
        "conversation_history": conversation_history,
        "constraints": constraints,
        "standard_dimensions": STANDARD_COMPARISON_DIMENSIONS,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def build_tool_step_user_prompt(
    query: str,
    plan_context: dict[str, Any],
    remaining_budget: int,
    supplement_round: int,
    max_supplement_rounds: int,
    observations: list[dict[str, Any]],
    unresolved_evidence_ids: list[str],
    discovered_entities: list[dict[str, Any]],
) -> str:
    payload = {
        "query": query,
        "plan_context": plan_context,
        "remaining_tool_budget": remaining_budget,
        "supplement_round": supplement_round,
        "max_supplement_rounds": max_supplement_rounds,
        "available_tools": TOOL_SPECIFICATIONS,
        "discovered_entities": discovered_entities,
        "unresolved_evidence_ids": unresolved_evidence_ids,
        "tool_observations": observations,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def build_synthesis_user_prompt(
    query: str,
    task_type: str,
    effective_constraints: dict[str, Any],
    entities: list[dict[str, Any]],
    comparison: dict[str, Any],
    verified_citations: list[dict[str, Any]],
    missing_information: list[dict[str, Any]],
    warnings: list[str],
    step_summaries: list[dict[str, Any]],
) -> str:
    payload = {
        "query": query,
        "task_type": task_type,
        "effective_constraints": effective_constraints,
        "entities": entities,
        "comparison": comparison,
        "verified_citations": verified_citations,
        "missing_information": missing_information,
        "warnings": warnings,
        "execution_steps": step_summaries,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)
