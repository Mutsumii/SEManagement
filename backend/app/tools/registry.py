"""Create one registry per research task (8-call budget)."""
import logging
import sqlite3
from time import monotonic
from pydantic import ValidationError
from .contracts import *
from .search_knowledge import search_knowledge
from .get_entity import get_entity
from .get_evidence import get_evidence
from .compare_entities import compare_entities
from .recommend_entities import recommend_entities

log=logging.getLogger(__name__)
ALLOWED={"search_knowledge":(SearchKnowledgeInput,search_knowledge),"get_entity":(GetEntityInput,get_entity),
         "get_evidence":(GetEvidenceInput,get_evidence),"compare_entities":(CompareEntitiesInput,compare_entities),
         "recommend_entities":(RecommendEntitiesInput,recommend_entities)}

class ToolRegistry:
    def __init__(self):
        self._tools={}
        self._calls=0

    def register(self,name:str,description:str,input_model,handler)->None:
        if name not in ALLOWED or name in self._tools or input_model is not ALLOWED[name][0]:
            raise ValueError("Unregistered or duplicate tool")
        self._tools[name]={"name":name,"description":description,"input_model":input_model,"handler":handler}

    def get(self,name:str):
        return self._tools.get(name)

    def list_tools(self)->list[str]:
        return list(self._tools)

    def call(self,name:str,arguments:dict)->ToolResult:
        if name not in ALLOWED:
            # Frozen ToolResult cannot represent an arbitrary unknown tool_name.
            raise ValueError("Tool is not in whitelist")
        start=monotonic()
        self._calls+=1
        try:
            if self._calls>8:
                result=failure(name,"VALIDATION_ERROR","Task tool call budget exhausted")
            elif not self.get(name):
                result=failure(name,"VALIDATION_ERROR","Tool is not registered")
            else:
                tool=self.get(name)
                try:
                    args=tool["input_model"].model_validate(arguments)
                    result=tool["handler"](args)
                except ValidationError:
                    result=failure(name,"VALIDATION_ERROR","Invalid tool arguments")
                except TimeoutError:
                    result=failure(name,"TOOL_TIMEOUT","Tool timed out",True)
                except sqlite3.Error:
                    log.exception("Database tool failure")
                    result=failure(name,"DATABASE_ERROR","Knowledge database unavailable",True)
                except Exception:
                    log.exception("Tool failure")
                    result=failure(name,"INTERNAL_ERROR","Tool execution failed")
            return result
        finally:
            log.info("tool=%s argument_keys=%s ok=%s elapsed_ms=%.1f evidence_ids=%s",name,sorted(arguments) if isinstance(arguments,dict) else [],getattr(locals().get("result"),"ok",False),(monotonic()-start)*1000,getattr(locals().get("result"),"evidence_ids",[]))

def create_registry():
    registry=ToolRegistry()
    for name,(model,handler) in ALLOWED.items():
        registry.register(name,name,model,handler)
    return registry
