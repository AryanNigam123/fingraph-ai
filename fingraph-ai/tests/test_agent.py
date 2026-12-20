"""Offline end-to-end test of the LangGraph agent with all I/O faked."""
from fingraph import agent


def test_agent_flow(monkeypatch):
    co = {"cik": 1045810, "ticker": "NVDA", "name": "NVIDIA CORP"}
    monkeypatch.setattr(agent.edgar, "resolve", lambda e: co)
    fact = {"source": "Vanguard Group", "stype": "Investor", "rel": "INVESTED_IN", "target": "NVIDIA", "ttype": "Company",
            "evidence": "Vanguard holds 8.6%", "docs": ["NVDA:DEF 14A:1"], "first_seen": "2025-05-01", "last_seen": "2025-05-01"}
    monkeypatch.setattr(agent.graph, "neighbors", lambda *a, **k: [fact])
    monkeypatch.setattr(agent.graph, "shortest_path", lambda *a, **k: None)
    monkeypatch.setattr(agent.graph, "document_info", lambda ids: {"NVDA:DEF 14A:1": {"url": "https://sec.gov/x"}})
    monkeypatch.setattr(agent.vector, "search", lambda *a, **k: [])
    monkeypatch.setattr(agent.metrics, "get_metrics", lambda cik: {})

    def fake_json(system, user, **kw):
        if "Classify" in system:
            return {"intent": "relationship", "entities": ["NVIDIA"]}
        return {"unsupported_claims": [], "confidence": 0.93}

    monkeypatch.setattr(agent.llm, "json_chat", fake_json)
    monkeypatch.setattr(agent.llm, "chat", lambda *a, **k: "Vanguard is a major holder of NVIDIA [G1].")

    out = agent.ask("Who are NVIDIA's major investors?")
    assert out["intent"] == "relationship"
    assert "[G1]" in out["answer"] and out["confidence"] == 0.93
    assert out["sources"][0]["url"] == "https://sec.gov/x"


def test_agent_without_evidence(monkeypatch):
    monkeypatch.setattr(agent.llm, "json_chat", lambda *a, **k: {"intent": "general", "entities": []})
    monkeypatch.setattr(agent.vector, "search", lambda *a, **k: [])
    out = agent.ask("anything")
    assert out["confidence"] == 0.0 and "Ingest" in out["answer"] or "ingest" in out["answer"]
