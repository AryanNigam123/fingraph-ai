"""LangGraph research agent: route -> resolve -> graph/vector/metrics retrieval -> answer -> verify (-> retry)."""
import re
from typing import Any, Dict, List, TypedDict

from langgraph.graph import END, StateGraph

from . import edgar, graph, llm, metrics, vector

INTENTS = ["relationship", "metrics", "compare", "risk", "general"]
MAX_PASSAGE_CHARS = 900


class State(TypedDict, total=False):
    question: str
    intent: str
    entities: List[str]
    companies: List[dict]
    facts: List[dict]
    path: Any
    passages: List[dict]
    metric_data: Dict[str, dict]
    evidence_text: str
    sources: List[dict]
    answer: str
    confidence: float
    unsupported: List[str]
    retries: int
    trace: List[str]


def _t(state: State, msg: str) -> List[str]:
    return state.get("trace", []) + [msg]


def route(state: State) -> dict:
    q = state["question"]
    try:
        data = llm.json_chat(
            f"Classify a financial research question. Return JSON {{\"intent\": one of {INTENTS}, "
            "\"entities\": [company names or tickers mentioned]}. "
            "relationship=investors/subsidiaries/partners/connections; metrics=numbers & trends for one company; "
            "compare=two or more companies; risk=risk factors/qualitative disclosures.",
            q,
        )
        intent = data.get("intent") if data.get("intent") in INTENTS else "general"
        entities = [str(e) for e in data.get("entities", []) if e]
    except Exception:
        intent, entities = "general", re.findall(r"\b[A-Z]{2,5}\b", q)
    return {"intent": intent, "entities": entities, "trace": _t(state, f"route: intent={intent}, entities={entities}")}


def resolve(state: State) -> dict:
    companies, seen = [], set()
    for e in state.get("entities", []):
        try:
            c = edgar.resolve(e)
        except Exception:
            continue
        if c["cik"] not in seen:
            seen.add(c["cik"])
            companies.append(c)
    return {"companies": companies, "trace": _t(state, f"resolve: {[c['ticker'] for c in companies]}")}


def graph_retrieve(state: State) -> dict:
    facts, path = [], None
    names = [c["name"] for c in state.get("companies", [])] or state.get("entities", [])
    try:
        for n in names[:3]:
            facts += graph.neighbors(n, depth=2 if state["intent"] == "relationship" else 1, limit=40)
        if len(names) >= 2:
            path = graph.shortest_path(names[0], names[1], max_hops=4)
    except Exception as e:
        return {"facts": [], "path": None, "trace": _t(state, f"graph: unavailable ({e})")}
    seen, uniq = set(), []
    for f in facts:
        key = (f["source"], f["rel"], f["target"])
        if key not in seen:
            seen.add(key)
            uniq.append(f)
    return {"facts": uniq, "path": path, "trace": _t(state, f"graph: {len(uniq)} facts, path={'yes' if path else 'no'}")}


def vector_retrieve(state: State) -> dict:
    q, comps, passages = state["question"], state.get("companies", []), []
    try:
        if comps:
            k = 6 if len(comps) == 1 else 4
            for c in comps[:3]:
                passages += vector.search(q, ticker=c["ticker"], k=k)
        else:
            passages = vector.search(q, k=6)
    except Exception as e:
        return {"passages": [], "trace": _t(state, f"vector: unavailable ({e})")}
    return {"passages": passages, "trace": _t(state, f"vector: {len(passages)} passages")}


def metrics_retrieve(state: State) -> dict:
    data = {}
    wants = state["intent"] in ("metrics", "compare") or re.search(r"revenue|income|profit|growth|assets|R&D", state["question"], re.I)
    if wants:
        for c in state.get("companies", [])[:3]:
            try:
                data[c["ticker"]] = {"name": c["name"], "cik": c["cik"], "series": metrics.get_metrics(c["cik"])}
            except Exception:
                pass
    return {"metric_data": data, "trace": _t(state, f"metrics: {list(data)}")}


def _build_evidence(state: State):
    sources, blocks = [], []
    doc_ids = {d for f in state.get("facts", []) for d in (f.get("docs") or [])[:1]}
    try:
        docs = graph.document_info(sorted(doc_ids))
    except Exception:
        docs = {}

    for i, p in enumerate(state.get("passages", [])[:10], 1):
        sid = f"S{i}"
        blocks.append(f"[{sid}] {p['company']} {p['form']} ({p['date']}), {p['section']}:\n{p['text'][:MAX_PASSAGE_CHARS]}")
        sources.append({"id": sid, "type": "passage", "title": f"{p['company']} {p['form']} {p['date']} - {p['section']}", "url": p.get("url"), "snippet": p["text"][:240]})

    for i, f in enumerate(state.get("facts", [])[:30], 1):
        gid = f"G{i}"
        d = docs.get((f.get("docs") or [None])[0], {})
        blocks.append(
            f"[{gid}] {f['source']} ({f['stype']}) -[{f['rel']}]-> {f['target']} ({f['ttype']}); "
            f"first seen {f.get('first_seen')}, last seen {f.get('last_seen')}; evidence: \"{f.get('evidence', '')}\""
        )
        sources.append({"id": gid, "type": "graph", "title": f"{f['source']} {f['rel']} {f['target']}", "url": d.get("url"), "snippet": f.get("evidence", "")})

    if state.get("path"):
        p = state["path"]
        chain = " -> ".join(p["nodes"])
        edges = "; ".join(f"{e['source']} {e['rel']} {e['target']}" for e in p["edges"])
        blocks.append(f"[P1] Shortest connection path: {chain}. Edges: {edges}")
        sources.append({"id": "P1", "type": "path", "title": "Shortest path in knowledge graph", "url": None, "snippet": chain})

    for n, (tk, m) in enumerate(state.get("metric_data", {}).items(), 1):
        lines = []
        for name, series in m["series"].items():
            lines.append(f"{name}: " + ", ".join(
                f"FY{s['fy']} {metrics.fmt_usd(s['value'])}" + (f" ({s['growth_yoy']:+}% YoY)" if s["growth_yoy"] is not None else "")
                for s in series))
        mid = f"M{n}"
        blocks.append(f"[{mid}] {m['name']} ({tk}) annual figures from SEC XBRL:\n" + "\n".join(lines))
        sources.append({"id": mid, "type": "metrics", "title": f"{m['name']} - SEC XBRL company facts", "url": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{m['cik']:010d}.json", "snippet": lines[0] if lines else ""})
    return "\n\n".join(blocks), sources


GEN_SYS = (
    "You are a financial research analyst. Answer ONLY from the numbered evidence. "
    "Cite every claim inline with its id like [S1], [G2], [M1], [P1]. Quote numbers with units and fiscal periods. "
    "If the evidence is insufficient for part of the question, say exactly what is missing. Be concise and structured."
)


def generate(state: State) -> dict:
    text, sources = _build_evidence(state)
    if not text:
        return {
            "answer": "I have no ingested evidence for this question yet. Ingest the relevant company first (e.g. `POST /ingest` or the sidebar in the UI), then ask again.",
            "sources": [], "evidence_text": "", "confidence": 0.0, "unsupported": [],
            "trace": _t(state, "generate: no evidence"),
        }
    user = f"Question: {state['question']}\n\nEvidence:\n{text}"
    if state.get("unsupported"):
        user += "\n\nA reviewer flagged these claims as unsupported; remove or correct them:\n- " + "\n- ".join(state["unsupported"])
    ans = llm.chat([{"role": "system", "content": GEN_SYS}, {"role": "user", "content": user}], max_tokens=1200)
    return {"answer": ans, "sources": sources, "evidence_text": text, "trace": _t(state, "generate: drafted answer")}


def verify(state: State) -> dict:
    if not state.get("evidence_text"):
        return {}
    try:
        data = llm.json_chat(
            "You are a strict fact-checker. Check every factual claim in ANSWER against EVIDENCE. "
            "Return JSON {\"unsupported_claims\": [str], \"confidence\": float 0-1}. "
            "confidence = fraction of claims fully supported, penalise wrong numbers heavily.",
            f"EVIDENCE:\n{state['evidence_text']}\n\nANSWER:\n{state['answer']}",
        )
        conf = float(data.get("confidence", 0.5))
        bad = [str(x) for x in data.get("unsupported_claims", [])][:5]
    except Exception:
        conf, bad = 0.5, []
    cited = set(re.findall(r"\[([SGMP]\d+)\]", state["answer"]))
    valid = {s["id"] for s in state.get("sources", [])}
    if not cited & valid:
        conf = min(conf, 0.3)  # an answer with no valid citations can't be trusted
    return {"confidence": round(max(0.0, min(conf, 1.0)), 2), "unsupported": bad, "retries": state.get("retries", 0) + (1 if bad else 0),
            "trace": _t(state, f"verify: confidence={conf:.2f}, unsupported={len(bad)}")}


def _after_verify(state: State) -> str:
    return "generate" if state.get("unsupported") and state.get("confidence", 1) < 0.6 and state.get("retries", 0) <= 1 else END


def build_agent():
    g = StateGraph(State)
    for name, fn in [("route", route), ("resolve", resolve), ("graph_retrieve", graph_retrieve),
                     ("vector_retrieve", vector_retrieve), ("metrics_retrieve", metrics_retrieve),
                     ("generate", generate), ("verify", verify)]:
        g.add_node(name, fn)
    g.set_entry_point("route")
    for a, b in [("route", "resolve"), ("resolve", "graph_retrieve"), ("graph_retrieve", "vector_retrieve"),
                 ("vector_retrieve", "metrics_retrieve"), ("metrics_retrieve", "generate"), ("generate", "verify")]:
        g.add_edge(a, b)
    g.add_conditional_edges("verify", _after_verify, {"generate": "generate", END: END})
    return g.compile()


_agent = None


def ask(question: str) -> dict:
    global _agent
    _agent = _agent or build_agent()
    s = _agent.invoke({"question": question, "retries": 0, "trace": []})
    return {k: s.get(k) for k in ("answer", "confidence", "sources", "intent", "unsupported", "trace")}
