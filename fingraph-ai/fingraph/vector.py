"""Qdrant vector store over filing chunks."""
import uuid

from .config import settings

COLLECTION = "filings"
_client = None
_model = None


def client():
    global _client
    if _client is None:
        from qdrant_client import QdrantClient

        _client = QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key or None)
    return _client


def model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer

        _model = SentenceTransformer(settings.embed_model)
    return _model


def embed(texts: list) -> list:
    return model().encode(texts, normalize_embeddings=True, batch_size=32).tolist()


def ensure_collection():
    from qdrant_client.models import Distance, PayloadSchemaType, VectorParams

    c = client()
    if not c.collection_exists(COLLECTION):
        dim = model().get_sentence_embedding_dimension()
        c.create_collection(COLLECTION, vectors_config=VectorParams(size=dim, distance=Distance.COSINE))
    try:
        c.create_payload_index(COLLECTION, "ticker", PayloadSchemaType.KEYWORD)
    except Exception:
        pass


def upsert_chunks(chunks: list, meta: dict) -> int:
    from qdrant_client.models import PointStruct

    ensure_collection()
    vecs = embed([c["text"] for c in chunks])
    points = [
        PointStruct(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{meta['doc_id']}#{c['chunk_id']}")),
            vector=v,
            payload={**meta, "chunk_id": c["chunk_id"], "section": c["section"], "text": c["text"]},
        )
        for c, v in zip(chunks, vecs)
    ]
    for i in range(0, len(points), 128):
        client().upsert(COLLECTION, points[i : i + 128])
    return len(points)


def search(query: str, ticker: str | None = None, k: int = 5) -> list:
    from qdrant_client.models import FieldCondition, Filter, MatchValue

    c = client()
    if not c.collection_exists(COLLECTION):
        return []
    flt = Filter(must=[FieldCondition(key="ticker", match=MatchValue(value=ticker))]) if ticker else None
    res = c.query_points(COLLECTION, query=embed([query])[0], query_filter=flt, limit=k, with_payload=True).points
    return [{**p.payload, "score": p.score} for p in res]
