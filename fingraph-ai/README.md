# 🕸️ FinGraph AI — Financial Knowledge Graph & Intelligence Assistant

An AI platform that turns SEC EDGAR filings into a **knowledge graph + vector index**, then uses a **LangGraph research agent** to answer multi-hop financial questions with **citations and a verification score**.

```
SEC EDGAR (10-K, DEF 14A, XBRL facts)
        │
  parse → section-aware chunks ──► Qdrant (vectors, MiniLM embeddings)
        │
  Groq LLM relation extraction ──► Neo4j (Company/Person/Investor/Subsidiary/Industry graph)
        │                                   with evidence quote, source doc, first_seen/last_seen
  XBRL company facts ───────────► metrics (revenue, income, R&D … + YoY growth)

LangGraph agent:  route → resolve → graph retrieve → vector retrieve → metrics → generate → verify ─┐
                                                                          ▲ (retry if claims unsupported) ┘
FastAPI  ◄──►  Streamlit UI (Ask · Cytoscape graph explorer · Connection finder · Financials)
```

## Features
| Phase | Status |
|---|---|
| Company search, filing ingestion, entity + relation extraction, Neo4j graph, hybrid graph+vector retrieval, cited answers | ✅ |
| Multi-hop investigation (shortest path), company comparison, metric trends, LangGraph agent, evidence verification + confidence | ✅ |
| Interactive graph visualization (Cytoscape.js), historical relationship tracking (`first_seen`/`last_seen` per edge) | ✅ |
| Automated research reports, cross-document contradiction detection | 🛣️ roadmap |

**Grounding safeguards:** extracted relations are dropped unless both entities literally appear in the source chunk; answers must cite `[S#]` passages, `[G#]` graph facts, `[M#]` metrics or `[P1]` paths; a second LLM pass fact-checks the draft, and the agent re-generates once if claims are unsupported.

## Run locally
Prereqs: Docker, a free [Groq API key](https://console.groq.com).

```bash
git clone <your-repo-url> && cd fingraph-ai
cp .env.example .env          # set GROQ_API_KEY and SEC_USER_AGENT ("FinGraphAI Your Name you@email.com")
docker compose up --build     # Neo4j + Qdrant + API (:8000) + UI (:7860)
```
Open http://localhost:7860, ingest a ticker (e.g. `NVDA`) from the sidebar, then ask questions.

Without Docker for the app itself:
```bash
docker compose up -d neo4j qdrant
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python ingest.py NVDA AMD                      # CLI ingestion
uvicorn fingraph.api:app --port 8000 &         # API docs at /docs
streamlit run ui/streamlit_app.py              # UI
pytest -q                                      # offline tests
```

## API
`POST /ingest {ticker, forms, max_extract_chunks}` → `job_id` · `GET /jobs/{id}` · `POST /ask {question}` · `GET /graph/{name}?depth=2` · `GET /path?a=&b=` · `GET /metrics/{ticker}` · `GET /search?q=` · `GET /stats`

## Example questions (after ingesting NVDA and AMD)
- Who are NVIDIA's major shareholders? *(from the DEF 14A beneficial-ownership table)*
- Which companies has NVIDIA acquired or partnered with?
- How has NVIDIA's revenue changed over the last 3 years?
- What risks does NVIDIA highlight in its latest 10-K?
- Compare NVIDIA and AMD on revenue growth and R&D spend.
- How are NVIDIA and AMD connected? (graph path)

## Deploy (all free tiers)
1. **Neo4j AuraDB Free** → create instance, copy `neo4j+s://…` URI + password.
2. **Qdrant Cloud** free cluster → copy URL + API key.
3. **Hugging Face Spaces** → New Space → SDK **Docker**. Push this repo to the Space, and prepend this to the Space's `README.md`:
   ```yaml
   ---
   title: FinGraph AI
   sdk: docker
   app_port: 7860
   ---
   ```
   Space → Settings → *Secrets*: `GROQ_API_KEY`, `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`, `QDRANT_URL`, `QDRANT_API_KEY`, `SEC_USER_AGENT`.
   (Any Docker host works too: Render, Railway, Fly.io — the image runs both API and UI via `start.sh`; give it ≥1 GB RAM for the embedding model.)
4. Ingest your demo companies from the deployed UI, so the live demo has data.

## Limitations (honest notes)
- Institutional investors come from the **DEF 14A** beneficial-ownership table (≥5% holders), not full 13F data.
- Relation extraction is LLM-based: precision is protected by grounding checks, but recall depends on `max_extract_chunks` and Groq free-tier rate limits.
- Subsidiaries listed in Exhibit 21 are not parsed yet (only the main filing document).
