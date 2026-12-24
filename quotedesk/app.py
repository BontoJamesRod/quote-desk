"""Local web app. Run: python -m quotedesk.app   then open http://127.0.0.1:8321"""
from __future__ import annotations
import argparse
import json
import pathlib
from typing import Any
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
from . import claude_reader, store

ROOT = pathlib.Path(__file__).resolve().parent.parent
WHO = "Demo user"  # the pilot has no sign-in. See docs/HANDOVER.md
app = FastAPI(title="Quote Desk", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.method != "GET":
        origin = request.headers.get("origin")
        if origin and origin.split("//")[-1] != request.headers.get("host"):
            return JSONResponse({"error": "Blocked: request came from another site."}, 403)
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Cache-Control"] = "no-store"
    return r


@app.exception_handler(RequestValidationError)
async def invalid(_, e):
    f = e.errors()[0]
    return JSONResponse({"error": f"Check the {f['loc'][-1]}: {f['msg'].lower()}."}, 422)


@app.exception_handler(store.Problem)
async def problem(_, e):
    return JSONResponse({"error": str(e)}, e.status)


class Rev(BaseModel):
    revision: int


class Correction(Rev):
    shipment: int
    field: str
    value: Any = None
    quote: str = Field("", max_length=500)


class Remove(Rev):
    shipment: int


class Timed(Rev):
    seconds: int | None = Field(None, ge=0, le=86400)


class Approval(Timed):
    reply: str = Field(max_length=10000)
    checked: bool = False


class NewEmail(BaseModel):
    sender: str = Field(max_length=200)
    subject: str = Field(max_length=300)
    body: str = Field(max_length=10000)
    received: str = Field("", max_length=10)


@app.get("/api/emails")
def emails():
    n = {v: len(list((ROOT / "recordings" / v).glob("*.json"))) for v in claude_reader.VERSIONS}
    return {"emails": store.list_emails(), "recordings": n, "live": claude_reader.live_mode()}


@app.post("/api/emails")
def new_email(b: NewEmail):
    return store.add_email(b.sender, b.subject, b.body, b.received, WHO)


@app.get("/api/emails/{eid}")
def one(eid: int):
    return store.get_email(eid)


@app.post("/api/emails/{eid}/correct")
def correct(eid: int, b: Correction):
    return store.correct(eid, b.revision, b.shipment, b.field, b.value, b.quote.strip(), WHO)


@app.post("/api/emails/{eid}/add-shipment")
def add(eid: int, b: Rev):
    return store.add_shipment(eid, b.revision, WHO)


@app.post("/api/emails/{eid}/remove-shipment")
def remove(eid: int, b: Remove):
    return store.remove_shipment(eid, b.revision, b.shipment, WHO)


@app.post("/api/emails/{eid}/approve")
def approve(eid: int, b: Approval):
    return store.approve(eid, b.revision, b.reply, WHO, b.checked, b.seconds)


@app.post("/api/emails/{eid}/set-aside")
def set_aside(eid: int, b: Timed):
    return store.set_aside(eid, b.revision, WHO, b.seconds)


@app.post("/api/emails/{eid}/reopen")
def reopen(eid: int, b: Rev):
    return store.reopen(eid, b.revision, WHO)


@app.post("/api/emails/{eid}/read-again")
def read_again(eid: int, b: Rev):
    return store.read_again(eid, b.revision, WHO)


@app.get("/api/usage")
def usage():
    return store.usage()


@app.get("/api/outbox")
def sent():
    return store.outbox()


@app.get("/api/results")
def results():
    out = {}
    for reader in ("rules", *claude_reader.VERSIONS):
        out[reader] = {}
        for s in ("practice", "hidden", "hard"):
            p = ROOT / "evals" / "results" / f"{reader}_{s}.json"
            out[reader][s] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    warn = {}
    for reader in out:
        warn[reader] = {}
        for s in ("practice", "hidden", "hard"):
            p = ROOT / "evals" / "results" / f"leftovers_{reader}_{s}.json"
            warn[reader][s] = {k: v for k, v in json.loads(p.read_text(encoding="utf-8")).items() if k != "rows"} if p.exists() else None
    return {"results": out, "unused_warning": warn, "model": claude_reader.MODEL, "effort": claude_reader.EFFORT}


@app.get("/")
def home():
    return FileResponse(ROOT / "static" / "index.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


def main():
    import uvicorn
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8321)
    ap.add_argument("--reset", action="store_true", help="put the demo inbox back to the start")
    a = ap.parse_args()
    store.setup(reset=a.reset)
    print(f"Quote Desk: http://127.0.0.1:{a.port}")
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
