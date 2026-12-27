"""Local OpenAI-compatible model server for TASK-003A diagnostics.

Only replaces the remote model service. Stage decisions are based on the system
prompt and actual tool observations, never on user keywords.
"""
from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.agent.prompts import (  # noqa: E402
    PLANNER_SYSTEM_PROMPT,
    SYNTHESIS_SYSTEM_PROMPT,
    TOOL_STEP_SYSTEM_PROMPT,
)


def _response_for(system_prompt: str, user_prompt: str) -> dict:
    payload = json.loads(user_prompt)
    history = payload.get("server_verified_history")
    if system_prompt == PLANNER_SYSTEM_PROMPT:
        if history:
            return {
                "task_type": "general_research",
                "target_queries": [],
                "target_entity_types": ["product"],
                "dimensions": [],
                "effective_constraints": {
                    "focus": [],
                    "deployment_context": None,
                    "must_include_evidence": True,
                },
                "plan": [
                    {
                        "step_id": "plan-1",
                        "description": "Continue research using the verified prior display result",
                    }
                ],
            }
        return {
            "task_type": "requirement_analysis",
            "target_queries": [payload["query"]],
            "target_entity_types": ["product"],
            "dimensions": ["memory_capacity_gb"],
            "effective_constraints": {
                "focus": ["memory_capacity_gb", "power_consumption_w", "price_usd"],
                "deployment_context": "large_model_inference",
                "must_include_evidence": True,
            },
            "plan": [{"step_id": "plan-1", "description": "Use existing recommendation capability"}],
        }
    if system_prompt == TOOL_STEP_SYSTEM_PROMPT:
        observations = payload.get("tool_observations") or []
        if history or any(
            item.get("tool_name") == "recommend_entities" for item in observations
        ):
            return {"action": "finish", "reason": "Diagnostic probe has no further scripted action"}
        return {
            "action": "call_tool",
            "tool_name": "recommend_entities",
            "arguments": {
                "query": payload["query"],
                "target_entity_type": "product",
                "hard_constraints": [
                    {
                        "attribute_key": "memory_capacity_gb",
                        "operator": "gte",
                        "value": 80,
                        "unit": "GB",
                    }
                ],
                "soft_preferences": [
                    {
                        "attribute_key": "power_consumption_w",
                        "direction": "minimize",
                        "importance": 5,
                        "unit": "W",
                    },
                    {
                        "attribute_key": "price_usd",
                        "direction": "minimize",
                        "importance": 4,
                        "unit": "USD",
                    },
                ],
                "ask_if_underspecified": False,
                "candidate_limit": 10,
            },
            "input_summary": "Scripted model chooses the existing recommendation tool",
        }
    if system_prompt == SYNTHESIS_SYSTEM_PROMPT:
        return {
            "summary": "TASK003A_MODEL_PROBE_ONLY",
            "sections": [],
            "additional_missing_information": [],
            "additional_warnings": [],
        }
    raise ValueError("Unknown system prompt")


def make_handler(log_path: Path):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            messages = body.get("messages") or []
            system_prompt = messages[0]["content"]
            user_prompt = messages[1]["content"]
            payload = json.loads(user_prompt)
            history = payload.get("server_verified_history")
            stage = (
                "planner"
                if system_prompt == PLANNER_SYSTEM_PROMPT
                else "tool_decision"
                if system_prompt == TOOL_STEP_SYSTEM_PROMPT
                else "synthesis"
            )
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(
                    json.dumps(
                        {
                            "stage": stage,
                            "query": payload.get("query"),
                            "history_present": history is not None,
                            "history": history,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
            response = _response_for(system_prompt, user_prompt)
            encoded = json.dumps(
                {
                    "id": "chatcmpl-task003a",
                    "object": "chat.completion",
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": json.dumps(response, ensure_ascii=False),
                            },
                            "finish_reason": "stop",
                        }
                    ],
                },
                ensure_ascii=False,
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, _format, *args):
            return

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8100)
    parser.add_argument("--log", required=True)
    args = parser.parse_args()
    log_path = Path(args.log)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(log_path))
    server.serve_forever()


if __name__ == "__main__":
    main()
