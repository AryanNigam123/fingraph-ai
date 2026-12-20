<div align="center">

# 🕸️ FinGraph AI

**A financial knowledge graph and research agent built on SEC EDGAR filings.**
Ask multi-hop questions about companies, investors and subsidiaries, and get answers backed by cited evidence and a verification score.

![Python](https://img.shields.io/badge/python-3.11-blue)
![LangGraph](https://img.shields.io/badge/agents-LangGraph-orange)
![Neo4j](https://img.shields.io/badge/graph-Neo4j-008CC1)
![Qdrant](https://img.shields.io/badge/vectors-Qdrant-DC244C)
![Groq](https://img.shields.io/badge/LLM-Groq-black)
![CI](https://github.com/AryanNigam123/fingraph-ai/actions/workflows/ci.yml/badge.svg)

[Live demo](#) · [Screenshots](#screenshots) · [Quick start](#quick-start) · [How it works](#how-it-works)

</div>

---

## Why this project

Plain semantic search over financial documents struggles with questions like *"How is company A connected to company B?"* or *"Which investors hold both?"*, because the answer is spread across many documents and depends on relationships, not just similar text.

FinGraph AI combines **Graph RAG** (relationships in Neo4j) with **vector RAG** (passages in Qdrant) and **structured financial data** (SEC XBRL), then lets a **LangGraph agent** decide what to retrieve and verify its own answer before returning it.

## Features

- **Filing ingestion** from SEC EDGAR: 10-K annual reports and DEF 14A proxy statements (including the ≥5% shareholder tables).
- **Knowledge graph construction.** An LLM extracts relationships such as `ACQUIRED`, `INVESTED_IN`, `SUBSIDIARY_OF` and `OPERATES_IN`. Every edge stores its evidence quote, source filing, and first/last-seen dates.
- **Hybrid retrieval** that combines graph traversal, vector search and financial metrics.
- **Multi-hop investigation.** A shortest-path search shows how two companies are connected.
- **Financial analysis.** Revenue, income, R&D and assets with year-over-year growth, and side-by-side comparison.
- **Cited, verified answers.** Every claim cites `[S#]` passages, `[G#]` graph facts, `[M#]` metrics or `[P1]` graph paths. A second LLM pass fact-checks the draft and assigns a confidence score.
- **Interactive graph explorer** (Cytoscape.js). Click any edge to see the quote that supports it.
- **Historical tracking.** Relationships carry `first_seen` and `last_seen`, so ingesting newer filings extends the timeline.

## Screenshots

> Add your own after the first run, and save them under `docs/`.
>
> `![Ask tab](docs/ask.png)` · `![Graph explorer](docs/graph.png)` · `![Connection finder](docs/path.png)`

## Architecture

```mermaid
flowchart TD
    subgraph Ingestion
        E[SEC EDGAR<br/>10-K · DEF 14A · XBRL] --> P[Parse + section-aware chunking]
        P --> V[(Qdrant<br/>vector index)]
        P --> X[LLM relation extraction<br/>+ grounding checks]
        X --> G[(Neo4j<br/>knowledge graph)]
        E --> M[Financial metrics<br/>XBRL facts]
    end

    subgraph Agent["LangGraph agent"]
        R[route] --> RS[resolve entities]
        RS --> GR[graph retrieve]
        GR --> VR[vector retrieve]
        VR --> MR[metrics retrieve]
        MR --> GEN[generate cited answer]
        GEN --> VER{verify}
        VER -- "unsupported claims" --> GEN
        VER -- "supported" --> OUT[answer + sources + confidence]
    end

    G -.-> GR
    V -.-> VR
    M -.-> MR
    UI[Streamlit UI] <--> API[FastAPI] <--> Agent
```

## Tech stack

| Layer | Technology |
|---|---|
| Language | Python 3.11 |
| LLM | Groq (`llama-3.3-70b-versatile` by default) |
| Agent orchestration | LangGraph |
| Graph database | Neo4j 5 |
| Vector database | Qdrant |
| Embeddings | Sentence Transformers (`all-MiniLM-L6-v2`) |
| Backend | FastAPI |
| Frontend | Streamlit + Cytoscape.js |
| Data source | SEC EDGAR (filings and XBRL company facts) |
| Packaging / CI | Docker, docker-compose, GitHub Actions |

## Graph schema

**Nodes:** `Company` · `Person` · `Investor` · `Subsidiary` · `Industry` (all stored as `:Entity` with a `type` property), plus `Document` (a filing) and `Metric`.

**Relationships:**

| Relationship | Direction |
|---|---|
| `FOUNDED_BY` | Company → Person |
| `OWNS` | Company → Subsidiary or Company |
| `SUBSIDIARY_OF` | Subsidiary → parent Company |
| `INVESTED_IN` | Investor / Company → Company |
| `ACQUIRED` | acquirer → acquired |
| `OPERATES_IN` | Company → Industry |
| `PARTNERS_WITH` | Company → Company |
| `SUPPLIES` | supplier → customer |
| `COMPETES_WITH` | Company → Company |
| `FILED` | Company → Document |
| `REPORTED` | Company → Metric |

Every business relationship stores `evidence`, `docs`, `first_seen` and `last_seen`.

Example, runnable in the Neo4j browser at `localhost:7474`:

```cypher
MATCH (i:Entity {type:'Investor'})-[r:INVESTED_IN]->(c:Entity {name:'NVIDIA'})
RETURN i.name, r.evidence, r.first_seen, r.last_seen
```

## Quick start

### Prerequisites
- Docker Desktop (give it at least 4 GB RAM)
- A free [Groq API key](https://console.groq.com)

### Run with Docker

```bash
git clone https://github.com/YOUR-USERNAME/fingraph-ai.git
cd fingraph-ai
cp .env.example .env
```

Edit `.env` and set:

```env
GROQ_API_KEY=gsk_...
SEC_USER_AGENT=FinGraphAI Your Name you@example.com   # SEC requires an identifying user-agent
```

Then start everything:

```bash
docker compose up --build
```

| Service | URL |
|---|---|
| UI | http://localhost:7860 |
| API docs | http://localhost:8000/docs |
| Neo4j browser | http://localhost:7474 (`neo4j` / `password123`) |

The first build takes several minutes (PyTorch and the embedding model).

### Run without Docker for the app

```bash
docker compose up -d neo4j qdrant
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn fingraph.api:app --port 8000 &
streamlit run ui/streamlit_app.py
```

## Usage

**1. Ingest a company**, either from the UI sidebar or the CLI:

```bash
python ingest.py NVDA AMD
```

or through the API:

```bash
curl -X POST localhost:8000/ingest -H 'content-type: application/json' \
     -d '{"ticker":"NVDA","forms":["10-K","DEF 14A"],"max_extract_chunks":40}'
```

**2. Ask questions**, for example:

- *Who are NVIDIA's major shareholders?*
- *Which companies has NVIDIA acquired or partnered with?*
- *How has NVIDIA's revenue changed over the last three years?*
- *What risks does NVIDIA highlight in its latest 10-K?*
- *Compare NVIDIA and AMD on revenue growth and R&D spend.*
- *How are NVIDIA and AMD connected?*

**3. Explore** the graph, the connection finder and the financial charts in the other tabs.

## API reference

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/ingest` | Start an ingestion job and get a `job_id` |
| `GET` | `/jobs/{job_id}` | Job status and progress log |
| `POST` | `/ask` | Ask a question and get the answer, sources, confidence and agent trace |
| `GET` | `/graph/{name}?depth=2` | Subgraph around an entity (nodes and edges) |
| `GET` | `/path?a=&b=&max_hops=4` | Shortest connection between two entities |
| `GET` | `/metrics/{ticker}` | Annual financial metrics with YoY growth |
| `GET` | `/search?q=` | Find entities by name |
| `GET` | `/stats` | Entity and relationship counts |
| `GET` | `/health` | Health check |

## How it works

### Ingestion
1. EDGAR is queried for the latest filing and the HTML is cleaned and split into overlapping chunks tagged with their 10-K section (e.g. *Item 1A, Risk Factors*).
2. All chunks are embedded and stored in Qdrant with ticker, form, date and URL metadata.
3. The chunks richest in relationship keywords (acquisitions, subsidiaries, beneficial owners and so on) go to the LLM for extraction. This keeps LLM cost and rate-limit use bounded.
4. Extracted relations are validated, and each one is written to Neo4j along with its evidence and dates.

### Reducing hallucination
- **Grounded extraction:** a relation is dropped if either entity name doesn't literally appear in the source chunk.
- **Schema enforcement:** only whitelisted entity types and relation types are accepted.
- **Name normalisation:** "NVIDIA Corp" and "NVIDIA Corporation" resolve to the same node.
- **Cited answers:** the generator may only use numbered evidence and must cite it.
- **Verification pass:** a separate LLM call checks every claim against the evidence. If claims are unsupported, the agent regenerates once. An answer without valid citations is capped at 0.3 confidence.

### Agent routing
The agent classifies each question (relationship, metrics, compare, risk or general) and gathers evidence from the graph, vectors and metrics before writing. Its step-by-step trace is returned with every answer, so you can see what it did.

## Project structure

```
fingraph/
  config.py     settings from environment
  edgar.py      SEC EDGAR client
  parse.py      HTML cleaning and chunking
  llm.py        Groq wrapper
  extract.py    relation extraction + validation
  graph.py      Neo4j queries
  vector.py     Qdrant + embeddings
  metrics.py    XBRL financial metrics
  pipeline.py   ingestion orchestration
  agent.py      LangGraph research agent
  api.py        FastAPI service
ui/streamlit_app.py   dashboard
ingest.py             CLI ingestion
tests/                offline unit tests
Dockerfile · start.sh · docker-compose.yml · .github/workflows/ci.yml
```

## Testing

```bash
pip install -r requirements-dev.txt
pytest -q
```

The tests run offline. They cover chunking, name normalisation, grounding rules, metric parsing, and a full agent run with all external services faked.

## Deployment

All of this fits on free tiers.

1. **Neo4j AuraDB Free.** Create an instance and note the `neo4j+s://…` URI and password.
2. **Qdrant Cloud.** Create a free cluster and note the URL and API key.
3. **Hugging Face Spaces.** Create a Space with the **Docker** SDK and push this repository to it. Add this header to the top of the Space's `README.md`:
   ```yaml
   ---
   title: FinGraph AI
   sdk: docker
   app_port: 7860
   ---
   ```
   Then add these in *Settings → Secrets*: `GROQ_API_KEY`, `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`, `QDRANT_URL`, `QDRANT_API_KEY`, `SEC_USER_AGENT`.
4. Ingest a few companies from the deployed UI so the demo has data.

Any Docker host (Render, Railway, Fly.io) also works. Give it at least 1 GB of RAM for the embedding model.

## Limitations

- Investor data comes from the ≥5% holders table in proxy statements, not from full 13F institutional-holdings data.
- Subsidiaries listed only in Exhibit 21 are not parsed yet.
- Relation extraction is LLM-based. Grounding checks protect precision, but recall depends on how many chunks you extract and on Groq's free-tier rate limits.
- Only the most recent filing of each form is ingested by default.
- Results are for research and learning purposes and are not financial advice.

## Roadmap

- [ ] Parse Exhibit 21 for complete subsidiary lists
- [ ] 13F ingestion for institutional holdings
- [ ] Automated multi-section research reports
- [ ] Contradiction detection across filings
- [ ] Time-slider view of how relationships change across years
- [ ] Evaluation set for extraction precision and answer faithfulness

## Acknowledgements

Data from [SEC EDGAR](https://www.sec.gov/edgar). Built with LangGraph, Neo4j, Qdrant, Groq, FastAPI and Streamlit.

## License

MIT. Add a `LICENSE` file before publishing.
