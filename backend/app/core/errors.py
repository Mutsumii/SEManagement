from uuid import uuid4
from fastapi.responses import JSONResponse

def envelope(data):
    return {"ok":True,"data":data,"request_id":"req_"+uuid4().hex}

def api_error(code,message,status,details=None):
    return JSONResponse(status_code=status,content={"ok":False,"error":{"code":code,"message":message,"details":details or []},"request_id":"req_"+uuid4().hex})
