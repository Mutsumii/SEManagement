from .contracts import CompareEntitiesInput, ToolResult, success, failure
from ..db.database import connect
from ..db.repositories import knowledge as repo

def compare_entities(args: CompareEntitiesInput) -> ToolResult:
    with connect() as conn:
        entities=[repo.entity(conn,i) for i in args.entity_ids]
        if any(e is None for e in entities):
            return failure("compare_entities","ENTITY_NOT_FOUND","One or more published entities not found")
        rows=[]; missing=[]; warnings=[]; citations=[]
        for key in args.dimensions:
            groups=[[a for a in e["attributes"] if a["key"]==key] for e in entities]
            attrs=[a for g in groups for a in g]
            units={a.get("unit") for a in attrs}
            types={a["value_type"] for a in attrs}
            incompatible=len(units)>1 or len(types)>1
            if incompatible:
                warnings.append(key+": inconsistent units or value types")
            row={"dimension":key,"display_name":attrs[0]["display_name"] if attrs else key,
                 "unit":next(iter(units)) if len(units)==1 else None,"values":[]}
            for e,g in zip(entities,groups):
                ids=list(dict.fromkeys(v for a in g for v in a["evidence_ids"]))
                value=None; status="missing"; display="Unknown"
                if not g or not ids:
                    missing.append(e["entity_id"]+":"+key)
                elif incompatible or len(g)>1 or any(a["value_type"]=="number" and a.get("normalized_value") is None for a in g):
                    status="not_comparable"
                    display="; ".join(str(a["value"])+(" "+a["unit"] if a.get("unit") else "") for a in g)
                    warnings.append(e["entity_id"]+":"+key+": conflicting or non-normalized data")
                else:
                    a=g[0]
                    value=a.get("normalized_value") if a.get("normalized_value") is not None else a["value"]
                    status="available"
                    display=str(value)+(" "+a["unit"] if a.get("unit") else "")
                citations.extend(ids)
                row["values"].append({"entity_id":e["entity_id"],"value":value,"display_value":display,"status":status,"evidence_ids":ids})
            rows.append(row)
        return success("compare_entities",{"entities":[{k:e[k] for k in ("entity_id","name")} for e in entities],"rows":rows},citations,missing,warnings)
