from typing import Literal
from fastapi import APIRouter, Query
from ...db.database import connect
from ...db.repositories import knowledge as repo
from ...core.errors import envelope

router=APIRouter()

@router.get("/knowledge/entities",operation_id="listKnowledgeEntities")
def list_entities(query:str="",entity_type:Literal["industry","product","technology"]|None=None,category:str|None=None,limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0)):
    with connect() as conn:
        items=[e for _,e in repo.search(conn,query,[entity_type] if entity_type else None,category)]
    return envelope({"items":items[offset:offset+limit],"total":len(items),"limit":limit,"offset":offset})

@router.get("/knowledge/entities/{entity_id}",operation_id="getKnowledgeEntity")
def get_entity(entity_id:str):
    with connect() as conn:
        e=repo.entity(conn,entity_id)
    if e is None:
        raise repo.KnowledgeError("ENTITY_NOT_FOUND","Published entity not found",404)
    return envelope(e)
