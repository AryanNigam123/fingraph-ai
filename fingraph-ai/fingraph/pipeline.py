"""End-to-end ingestion: EDGAR -> parse -> vectors + graph + metrics."""
import re
import time

from . import edgar, extract, graph, metrics, parse, vector
from .config import settings

SIGNAL = re.compile(
    r"subsidiar|acqui|invest|partner|collaborat|founded|co-founder|beneficial|owns?\b|holds?\b|"
    r"stockholder|shareholder|competitor|compete|supplier|customer|segment|joint venture",
    re.I,
)


def _top_chunks(chunks: list, n: int) -> list:
    scored = sorted(chunks, key=lambda c: len(SIGNAL.findall(c["text"])), reverse=True)[:n]
    return sorted([c for c in scored if SIGNAL.search(c["text"])], key=lambda c: c["chunk_id"])


def ingest(ticker: str, forms=("10-K", "DEF 14A"), max_extract_chunks: int = 40, progress=print) -> dict:
    graph.init_schema()
    co = edgar.resolve(ticker)
    progress(f"Resolved {ticker} -> {co['name']} (CIK {co['cik']})")
    summary = {"company": co["name"], "ticker": co["ticker"], "documents": [], "relations": 0, "chunks": 0}

    for form in forms:
        found = edgar.filings(co["cik"], form, n=1)
        if not found:
            progress(f"No {form} filing found, skipping")
            continue
        f = found[0]
        doc_id = f"{co['ticker']}:{form}:{f['accession']}"
        progress(f"Downloading {form} filed {f['date']}")
        text = parse.html_to_text(edgar.fetch_document(f["url"]))
        chunks = parse.chunk_text(text)
        progress(f"Parsed {len(chunks)} chunks; embedding into Qdrant")
        meta = {"doc_id": doc_id, "ticker": co["ticker"], "company": co["name"], "form": form, "date": f["date"], "url": f["url"]}
        vector.upsert_chunks(chunks, meta)
        graph.upsert_document({"id": doc_id, "form": form, "date": f["date"], "url": f["url"]}, co)

        cands = _top_chunks(chunks, max_extract_chunks)
        progress(f"Extracting relationships from {len(cands)} high-signal chunks")
        rels = []
        for i, c in enumerate(cands, 1):
            try:
                rels += extract.extract_relations(c["text"], co["name"])
            except Exception as e:  # keep going on a bad chunk / rate limit
                progress(f"  chunk {c['chunk_id']} failed: {e}")
            time.sleep(settings.extract_delay)
        n = graph.upsert_relations(rels, doc_id, f["date"])
        progress(f"Stored {n} relationships from {form}")
        summary["documents"].append(doc_id)
        summary["relations"] += n
        summary["chunks"] += len(chunks)

    try:
        graph.upsert_metrics(co, metrics.get_metrics(co["cik"]))
        progress("Stored financial metrics")
    except Exception as e:
        progress(f"Metrics skipped: {e}")
    progress("Done")
    return summary
