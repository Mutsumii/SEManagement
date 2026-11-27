from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator
from ...db.repositories import knowledge as repo
from ...core.errors import envelope

router=APIRouter()

class StrictModel(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)

class Preview(StrictModel):
    dataset:dict
class Commit(StrictModel):
    preview_id:str=Field(min_length=1)
    confirmed_by:str=Field(min_length=1)
    @field_validator("confirmed_by","preview_id")
    @classmethod
    def nonblank(cls,v):
        if not v.strip(): raise ValueError("Must not be blank")
        return v
class Publish(StrictModel):
    reviewed_by:str=Field(min_length=1)
    review_note:str
    @field_validator("reviewed_by")
    @classmethod
    def nonblank(cls,v):
        if not v.strip(): raise ValueError("Must not be blank")
        return v
class Revise(StrictModel):
    revised_by:str=Field(min_length=1)
    reason:str=Field(min_length=1)
    entity:dict
    @field_validator("revised_by","reason")
    @classmethod
    def nonblank(cls,v):
        if not v.strip(): raise ValueError("Must not be blank")
        return v

@router.post("/admin/import/preview",operation_id="previewImport")
def preview(body:Preview):
    return envelope(repo.preview(body.dataset))

@router.post("/admin/import/commit",operation_id="commitImport")
def commit(body:Commit):
    return envelope(repo.commit_import(body.preview_id,body.confirmed_by))

@router.post("/admin/entities/{entity_id}/publish",operation_id="publishEntity")
def publish(entity_id:str,body:Publish):
    return envelope(repo.publish(entity_id,body.reviewed_by,body.review_note))

@router.post("/admin/entities/{entity_id}/revise",operation_id="reviseEntity")
def revise(entity_id:str,body:Revise):
    return envelope(repo.revise(entity_id,body.entity,body.revised_by,body.reason))
