import uuid
from typing import List

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from . import agent, edgar, graph, metrics, pipeline

app = FastAPI(title="FinGraph AI", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

JOBS: dict = {}


class IngestReq(BaseModel):
    ticker: str
    forms: List[str] = ["10-K", "DEF 14A"]
    max_extract_chunks: int = 40


class AskReq(BaseModel):
    question: str


def _run_job(job_id: str, req: IngestReq):
    job = JOBS[job_id]
    job["status"] = "running"
    try:
        job["result"] = pipeline.ingest(req.ticker, tuple(req.forms), req.max_extract_chunks, progress=job["log"].append)
        job["status"] = "done"
    except Exception as e:
        job["status"], job["error"] = "failed", str(e)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ingest")
def ingest(req: IngestReq, bg: BackgroundTasks):
    job_id = uuid.uuid4().hex[:8]
    JOBS[job_id] = {"status": "queued", "log": [], "ticker": req.ticker}
    bg.add_task(_run_job, job_id, req)
    return {"job_id": job_id}


@app.get("/jobs/{job_id}")
def job(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(404, "unknown job")
    return JOBS[job_id]


@app.post("/ask")
def ask(req: AskReq):
    try:
        return agent.ask(req.question)
    except RuntimeError as e:
        raise HTTPException(503, str(e))


def _elements(edges: list, center: str | None = None) -> dict:
    nodes, out = {}, []
    for e in edges:
        nodes[e["source"]] = e["stype"]
        nodes[e["target"]] = e["ttype"]
        out.append({k: e[k] for k in ("source", "target", "rel", "evidence", "first_seen", "last_seen")})
    return {"nodes": [{"id": n, "type": t, "center": n == center} for n, t in nodes.items()], "edges": out}


@app.get("/graph/{name}")
def subgraph(name: str, depth: int = Query(1, ge=1, le=3), limit: int = Query(60, le=200)):
    ent = graph.find_entity(name)
    if not ent:
        raise HTTPException(404, f"'{name}' not in the graph - ingest it first")
    return _elements(graph.neighbors(name, depth, limit), center=ent["name"])


@app.get("/path")
def path(a: str, b: str, max_hops: int = Query(4, ge=1, le=6)):
    p = graph.shortest_path(a, b, max_hops)
    if not p:
        raise HTTPException(404, "no connection found within the hop limit")
    return p


@app.get("/search")
def search(q: str):
    return graph.search_entities(q)


@app.get("/metrics/{ticker}")
def get_metrics(ticker: str):
    try:
        co = edgar.resolve(ticker)
        return {"company": co, "metrics": metrics.get_metrics(co["cik"])}
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.get("/stats")
def stats():
    return graph.stats()
