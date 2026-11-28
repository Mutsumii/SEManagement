import copy
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db.database import connect,initialize
from app.tools.registry import create_registry
from app.db.repositories.knowledge import validate_dataset

T="2026-11-18T00:00:00Z"
def dataset():
    entities=[]; evidence=[]
    source={"source_id":"fixture-source","title":"Synthetic unit test fixture only","source_type":"other","accessed_at":T}
    for i in ("a","b"):
        eid="fixture-"+i
        e={"entity_id":eid,"entity_type":"product","name":"Synthetic "+i,"normalized_name":"synthetic "+i,"aliases":["alias-"+i],"attributes":[],"status":"published","version":1,"created_at":T,"updated_at":T}
        if i=="a":
            a={"attribute_id":"attr-"+i,"entity_id":eid,"key":"memory_capacity_gb","comparison_key":"memory_capacity_gb","display_name":"Memory","value_type":"number","value":42,"normalized_value":42,"unit":"GB","evidence_ids":["ev-"+i]}
            e["attributes"].append(a)
            evidence.append({"evidence_id":"ev-"+i,"source_id":"fixture-source","entity_id":eid,"attribute_id":"attr-"+i,"locator":"fixture","quote":"synthetic fixture value","captured_at":T})
        entities.append(e)
    return {"dataset_version":"1.0","entities":entities,"sources":[source],"evidence":evidence}

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv("G02_DB_PATH",str(tmp_path/"test.db"))
    for key in ("LLM_PROVIDER","LLM_BASE_URL","LLM_API_KEY","LLM_MODEL"):
        # Empty process values prevent the repository .env from being loaded
        # into unit tests that must exercise the LLM-unavailable path.
        monkeypatch.setenv(key,"")
    with TestClient(app) as c:
        yield c

def data(r):
    assert r.status_code==200,r.text
    return r.json()["data"]

def import_pending(c,d=None):
    p=data(c.post("/api/v1/admin/import/preview",json={"dataset":d or dataset()}))
    assert p["valid"],p
    result=data(c.post("/api/v1/admin/import/commit",json={"preview_id":p["preview_id"],"confirmed_by":"test"}))
    assert result["created_count"]==2
    return p

def publish(c,e="fixture-a"):
    return data(c.post("/api/v1/admin/entities/"+e+"/publish",json={"reviewed_by":"test","review_note":"synthetic test"}))

def test_health_and_contract_paths(client):
    assert data(client.get("/api/v1/health"))["database"]=="ok"
    root=Path(__file__).resolve().parents[2]
    contract=json.loads((root/"contracts/openapi.json").read_text(encoding="utf-8"))
    assert set(app.openapi()["paths"])==set(contract["paths"])

def test_import_publish_tools(client):
    p=import_pending(client)
    assert data(client.get("/api/v1/knowledge/entities"))["total"]==0
    assert client.get("/api/v1/evidence/ev-a").status_code==404
    assert not create_registry().call("get_entity",{"entity_id":"fixture-a"}).ok
    assert client.post("/api/v1/admin/import/commit",json={"preview_id":p["preview_id"],"confirmed_by":"test"}).status_code==404
    assert publish(client)["status"]=="published"
    publish(client,"fixture-b")
    assert data(client.get("/api/v1/knowledge/entities?query=alias-a"))["total"]==1
    assert data(client.get("/api/v1/knowledge/entities/fixture-a"))["entity_id"]=="fixture-a"
    assert data(client.get("/api/v1/evidence/ev-a"))["source"]["source_id"]=="fixture-source"
    r=create_registry()
    assert r.call("search_knowledge",{"query":"alias-a"}).data["items"][0]["matched_by"]=="alias"
    assert r.call("get_entity",{"entity_id":"fixture-a"}).evidence_ids==["ev-a"]
    assert r.call("get_evidence",{"evidence_ids":["ev-a"]}).ok
    c=r.call("compare_entities",{"entity_ids":["fixture-a","fixture-b"],"dimensions":["memory_capacity_gb"]})
    assert c.ok,c
    assert [x["status"] for x in c.data["rows"][0]["values"]]==["available","missing"]
    assert c.missing_fields==["fixture-b:memory_capacity_gb"]
    assert c.evidence_ids==["ev-a"]

    fallback=r.call("search_knowledge",{"query":"完全不存在的需求关键词","entity_types":["product"],"limit":10})
    assert fallback.ok
    assert len(fallback.data["items"])==2
    assert all(item["matched_by"]=="keyword" for item in fallback.data["items"])
    assert fallback.warnings

    specific=r.call("search_knowledge",{"query":"product-does-not-exist-zx9","entity_types":["product"],"limit":10})
    assert specific.ok
    assert specific.data["items"]==[]

def test_duplicate_and_invalid(client):
    d=dataset()
    d["evidence"][0]["source_id"]="absent"
    assert validate_dataset(d)
    p=data(client.post("/api/v1/admin/import/preview",json={"dataset":d}))
    assert not p["valid"] and p["errors"]
    import_pending(client)
    p=data(client.post("/api/v1/admin/import/preview",json={"dataset":dataset()}))
    assert not p["valid"] and p["duplicate_candidates"]
    assert client.get("/api/v1/knowledge/entities?limit=101").status_code==422
    assert client.post("/api/v1/admin/import/commit",json={"preview_id":"x","confirmed_by":" "}).status_code==422

def test_registry_errors_and_limit(client):
    r=create_registry()
    assert r.call("search_knowledge",{"query":"x","limit":51}).error.code=="VALIDATION_ERROR"
    assert r.call("get_entity",{"entity_id":"unknown"}).error.code=="ENTITY_NOT_FOUND"
    with pytest.raises(ValueError): r.call("publish",{})
    for i in range(6): assert r.call("search_knowledge",{"query":"x"}).ok
    assert not r.call("search_knowledge",{"query":"x"}).ok

def test_revision_history(client):
    import_pending(client)
    e=publish(client)
    revised=copy.deepcopy(e); revised.update(name="Synthetic renamed",version=2)
    req={"revised_by":"test","reason":"metadata correction","entity":revised}
    draft=data(client.post("/api/v1/admin/entities/fixture-a/revise",json=req))
    assert draft["status"]=="pending_review" and draft["version"]==2
    # Keep the last approved version visible until the revised version is published.
    assert data(client.get("/api/v1/knowledge/entities/fixture-a"))["version"]==1
    assert data(client.get("/api/v1/knowledge/entities?query=Synthetic+a"))["total"]==1
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM entity_history WHERE entity_id='fixture-a'").fetchone()[0]==1
    assert publish(client)["version"]==2

def test_revision_new_fact_requires_evidence(client):
    import_pending(client)
    e=publish(client)
    e["version"]=2;e["attributes"][0]["value"]=99
    r=client.post("/api/v1/admin/entities/fixture-a/revise",json={"revised_by":"test","reason":"change fact","entity":e})
    assert r.status_code==422
    assert data(client.get("/api/v1/knowledge/entities/fixture-a"))["version"]==1

def test_research_unavailable(client):
    r=client.post("/api/v1/research/run",json={"query":"test"})
    assert r.status_code==200,r.text
    assert r.json()["status"]=="failed" and r.json()["error"]["code"]=="LLM_UNAVAILABLE"
    assert client.post("/api/v1/research/run",json={"query":""}).status_code==422

def test_rollback_on_conflicting_evidence(client):
    p=import_pending(client)
    d=dataset()
    # A source matching an existing ID but with different content must not overwrite it.
    d["sources"][0]["title"]="conflicting source"
    for e in d["entities"]:
        e["entity_id"]+="2";e["normalized_name"]+="2"
        for a in e["attributes"]:
            a["entity_id"]+="2";a["attribute_id"]+="2";a["evidence_ids"]=[v+"2" for v in a["evidence_ids"]]
    for v in d["evidence"]:
        v["entity_id"]+="2";v["attribute_id"]+="2";v["evidence_id"]+="2"
    p=data(client.post("/api/v1/admin/import/preview",json={"dataset":d}))
    assert not p["valid"] and p["errors"]
    r=client.post("/api/v1/admin/import/commit",json={"preview_id":p["preview_id"],"confirmed_by":"test"})
    assert r.status_code==404
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM entities").fetchone()[0]==2

def test_evidence_missing_and_response_contract(client):
    from jsonschema import Draft202012Validator, FormatChecker
    from referencing import Registry, Resource
    root=Path(__file__).resolve().parents[2]/"contracts"
    schemas={p.name:json.loads(p.read_text(encoding="utf-8")) for p in root.glob("*.schema.json")}
    openapi=json.loads((root/"openapi.json").read_text(encoding="utf-8"))
    base="https://g02.local/contracts/openapi.json"
    registry=Registry().with_resources([(v["$id"],Resource.from_contents(v)) for v in schemas.values()])
    document={"$schema":"https://json-schema.org/draft/2020-12/schema","$id":base,"components":openapi["components"]}
    registry=registry.with_resource(base,Resource.from_contents(document))
    def check(r,name):
        Draft202012Validator({"$ref":base+"#/components/schemas/"+name},registry=registry,format_checker=FormatChecker()).validate(r.json())
    check(client.get("/api/v1/health"),"HealthEnvelope")
    p=client.post("/api/v1/admin/import/preview",json={"dataset":dataset()})
    check(p,"ImportPreviewEnvelope")
    check(client.post("/api/v1/admin/import/commit",json={"preview_id":p.json()["data"]["preview_id"],"confirmed_by":"test"}),"ImportCommitEnvelope")
    check(client.post("/api/v1/admin/entities/fixture-a/publish",json={"reviewed_by":"test","review_note":""}),"EntityEnvelope")
    check(client.get("/api/v1/knowledge/entities"),"EntityListEnvelope")
    check(client.get("/api/v1/knowledge/entities/fixture-a"),"EntityEnvelope")
    check(client.get("/api/v1/evidence/ev-a"),"EvidenceEnvelope")
    check(client.get("/api/v1/evidence/unknown"),"ApiError")
    out=create_registry().call("get_evidence",{"evidence_ids":["unknown"]})
    assert out.ok and out.data=={"items":[]} and out.missing_fields==["unknown"]

def test_csv_conversion_matches_frontend(client):
    import io, csv
    from app.services.csv_converter import parse_dataset_csv, DatasetCSVError
    d=dataset()
    output=io.StringIO(newline="")
    writer=csv.DictWriter(output,fieldnames=["record_type","data"])
    writer.writeheader()
    for kind,records in (("entity",d["entities"]),("source",d["sources"]),("evidence",d["evidence"])):
        for record in records:
            writer.writerow({"record_type":kind,"data":json.dumps(record)})
    converted=parse_dataset_csv("\ufeff"+output.getvalue())
    assert converted==d
    preview=data(client.post("/api/v1/admin/import/preview",json={"dataset":converted}))
    assert preview["valid"],preview
    for broken in ("record_type,data\nbad,{}\n", "record_type,data\nentity,not-json\n", "wrong,data\nentity,{}\n"):
        with pytest.raises(DatasetCSVError):
            parse_dataset_csv(broken)


def test_midterm_poc_dataset_imports_as_pending_review(client):
    root=Path(__file__).resolve().parents[2]
    d=json.loads(
        (root/"data/seed/poc/midterm-poc-dataset.json").read_text(encoding="utf-8")
    )
    assert validate_dataset(d)==[]
    p=data(client.post("/api/v1/admin/import/preview",json={"dataset":d}))
    assert p["valid"],p
    assert (p["entity_count"],p["source_count"],p["evidence_count"])==(60,58,80)
    result=data(client.post("/api/v1/admin/import/commit",json={"preview_id":p["preview_id"],"confirmed_by":"integration-test"}))
    assert result["created_count"]==60
    assert data(client.get("/api/v1/knowledge/entities"))["total"]==0


def test_published_snapshot_remains_accessible_during_revision(client):
    import_pending(client)
    old=publish(client)
    revised=copy.deepcopy(old)
    revised.update(version=2,name="Synthetic revised A")
    res=data(client.post("/api/v1/admin/entities/fixture-a/revise",json={"revised_by":"tester","reason":"correct title","entity":revised}))
    assert res["status"]=="pending_review"
    entity_before=data(client.get("/api/v1/knowledge/entities/fixture-a"))
    assert entity_before["name"]==old["name"]
    assert entity_before["version"]==1
    assert data(client.get("/api/v1/evidence/ev-a"))["evidence_id"]=="ev-a"
    assert create_registry().call("search_knowledge",{"query":old["name"]}).data["items"][0]["version"]==1
    latest=publish(client)
    assert latest["name"]=="Synthetic revised A"
    assert latest["version"]==2
    assert data(client.get("/api/v1/knowledge/entities/fixture-a"))["version"]==2


def test_conflicting_comparison_units_are_not_comparable(client):
    d=dataset()
    other=copy.deepcopy(d["entities"][0]["attributes"][0])
    other.update(attribute_id="attr-b",entity_id="fixture-b",evidence_ids=["ev-b"],value=43000,normalized_value=43000,unit="MB")
    d["entities"][1]["attributes"]=[other]
    ev=copy.deepcopy(d["evidence"][0])
    ev.update(evidence_id="ev-b",entity_id="fixture-b",attribute_id="attr-b")
    d["evidence"].append(ev)
    import_pending(client,d)
    publish(client,"fixture-a")
    publish(client,"fixture-b")
    out=create_registry().call("compare_entities",{"entity_ids":["fixture-a","fixture-b"],"dimensions":["memory_capacity_gb"]})
    assert out.ok,out
    assert out.warnings
    assert [v["status"] for v in out.data["rows"][0]["values"]]==["not_comparable","not_comparable"]


def test_missing_evidence_blocks_publish_and_unpublished_remains_hidden(client):
    d=dataset()
    d["entities"][0]["attributes"][0]["evidence_ids"]=[]
    import_pending(client,d)
    result=client.post("/api/v1/admin/entities/fixture-a/publish",json={"reviewed_by":"tester","review_note":""})
    assert result.status_code==422
    assert data(client.get("/api/v1/knowledge/entities"))["total"]==0
    assert create_registry().call("search_knowledge",{"query":"Synthetic"}).data["items"]==[]


def test_transaction_and_sql_injection_protection(client):
    import_pending(client)
    publish(client)
    out=data(client.get("/api/v1/knowledge/entities",params={"query":"' OR 1=1--"}))
    assert out["total"]==0
    with connect() as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0]==1
        assert conn.execute("SELECT COUNT(*) FROM published_snapshots").fetchone()[0]==1

def test_frontend_revision_payload_auto_increments_version(client):
    import_pending(client)
    approved=publish(client)
    revised=copy.deepcopy(approved)
    revised["name"]="Changed title"
    # The actual frontend sends version=1, because the JSON editor copies the
    # published object without changing its version.
    response=data(client.post("/api/v1/admin/entities/fixture-a/revise",json={
        "revised_by":"test","reason":"title correction","entity":revised
    }))
    assert response["version"]==2
    assert response["status"]=="pending_review"
    assert data(client.get("/api/v1/knowledge/entities/fixture-a"))["name"]==approved["name"]
    assert publish(client)["name"]=="Changed title"
