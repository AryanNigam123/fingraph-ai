"""Neo4j knowledge graph: upserts + multi-hop queries."""
from collections import defaultdict

from .config import settings
from .extract import RELATIONS, canonical, entity_id

_driver = None

_EDGE_RETURN = """
RETURN DISTINCT startNode(r).name AS source, startNode(r).type AS stype, type(r) AS rel,
       endNode(r).name AS target, endNode(r).type AS ttype, r.evidence AS evidence,
       r.docs AS docs, r.first_seen AS first_seen, r.last_seen AS last_seen
"""


def driver():
    global _driver
    if _driver is None:
        from neo4j import GraphDatabase

        _driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password))
    return _driver


def _run(query: str, **params) -> list:
    with driver().session() as s:
        return [dict(r) for r in s.run(query, **params)]


def init_schema():
    _run("CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (e:Entity) REQUIRE e.id IS UNIQUE")
    _run("CREATE CONSTRAINT doc_id IF NOT EXISTS FOR (d:Document) REQUIRE d.id IS UNIQUE")
    _run("CREATE INDEX entity_name IF NOT EXISTS FOR (e:Entity) ON (e.name)")


def upsert_document(doc: dict, company: dict):
    """doc: {id, form, date, url}; company: {name, ticker, cik}."""
    _run(
        """
        MERGE (d:Document {id:$doc.id}) SET d += $doc
        MERGE (c:Entity {id:$cid}) ON CREATE SET c.name=$cname, c.type='Company'
        SET c.ticker=$ticker, c.cik=$cik
        MERGE (c)-[:FILED]->(d)
        """,
        doc=doc, cid=entity_id(company["name"]), cname=canonical(company["name"]),
        ticker=company["ticker"], cik=company["cik"],
    )


def upsert_relations(rels: list, doc_id: str, doc_date: str) -> int:
    by_rel = defaultdict(list)
    for r in rels:
        assert r["relation"] in RELATIONS  # guards the f-string below against injection
        by_rel[r["relation"]].append(
            {
                "sid": entity_id(r["source"]), "source": r["source"], "stype": r["source_type"],
                "tid": entity_id(r["target"]), "target": r["target"], "ttype": r["target_type"],
                "evidence": r["evidence"],
            }
        )
    for rel, rows in by_rel.items():
        _run(
            f"""
            UNWIND $rows AS row
            MERGE (a:Entity {{id: row.sid}}) ON CREATE SET a.name=row.source, a.type=row.stype
            MERGE (b:Entity {{id: row.tid}}) ON CREATE SET b.name=row.target, b.type=row.ttype
            MERGE (a)-[r:{rel}]->(b)
            ON CREATE SET r.first_seen=$date, r.docs=[], r.evidence=row.evidence
            SET r.first_seen = CASE WHEN r.first_seen > $date THEN $date ELSE r.first_seen END,
                r.last_seen  = CASE WHEN r.last_seen IS NULL OR r.last_seen < $date THEN $date ELSE r.last_seen END,
                r.docs = CASE WHEN $doc IN r.docs THEN r.docs ELSE r.docs + $doc END
            """,
            rows=rows, date=doc_date, doc=doc_id,
        )
    return len(rels)


def upsert_metrics(company: dict, metrics: dict):
    rows = [
        {"id": f"{company['ticker']}:{name}:{p['period_end']}", "name": name, **p}
        for name, series in metrics.items() for p in series
    ]
    _run(
        """
        MATCH (c:Entity {id:$cid})
        UNWIND $rows AS row
        MERGE (m:Metric {id: row.id}) SET m.name=row.name, m.period_end=row.period_end,
              m.value=row.value, m.growth_yoy=row.growth_yoy
        MERGE (c)-[:REPORTED]->(m)
        """,
        cid=entity_id(company["name"]), rows=rows,
    )


def find_entity(name: str):
    rows = _run(
        """
        MATCH (e:Entity) WHERE e.id = $id OR toLower(e.name) CONTAINS toLower($name) OR toLower(e.ticker) = toLower($name)
        RETURN e.id AS id, e.name AS name, e.type AS type, e.ticker AS ticker
        ORDER BY (e.id = $id) DESC, size(e.name) ASC LIMIT 1
        """,
        id=entity_id(name), name=canonical(name),
    )
    return rows[0] if rows else None


def search_entities(q: str, limit: int = 10) -> list:
    return _run(
        "MATCH (e:Entity) WHERE toLower(e.name) CONTAINS toLower($q) "
        "RETURN e.name AS name, e.type AS type, e.ticker AS ticker LIMIT $limit",
        q=q, limit=limit,
    )


def neighbors(name: str, depth: int = 1, limit: int = 60) -> list:
    ent = find_entity(name)
    if not ent:
        return []
    depth = max(1, min(int(depth), 3))
    return _run(
        f"""
        MATCH p=(e:Entity {{id:$id}})-[*1..{depth}]-(n:Entity)
        WHERE all(x IN relationships(p) WHERE type(x) IN $types)
        UNWIND relationships(p) AS r
        WITH DISTINCT r
        {_EDGE_RETURN}
        LIMIT $limit
        """,
        id=ent["id"], types=RELATIONS, limit=limit,
    )


def shortest_path(a: str, b: str, max_hops: int = 4):
    ea, eb = find_entity(a), find_entity(b)
    if not ea or not eb:
        return None
    max_hops = max(1, min(int(max_hops), 6))
    rows = _run(
        f"""
        MATCH (a:Entity {{id:$a}}), (b:Entity {{id:$b}})
        MATCH p=shortestPath((a)-[*..{max_hops}]-(b))
        WHERE all(x IN relationships(p) WHERE type(x) IN $types)
        RETURN [n IN nodes(p) | n.name] AS nodes,
               [r IN relationships(p) | {{source: startNode(r).name, rel: type(r), target: endNode(r).name,
                                          evidence: r.evidence, docs: r.docs}}] AS edges
        """,
        a=ea["id"], b=eb["id"], types=RELATIONS,
    )
    return rows[0] if rows else None


def document_info(doc_ids: list) -> dict:
    if not doc_ids:
        return {}
    rows = _run("MATCH (d:Document) WHERE d.id IN $ids RETURN d.id AS id, d.url AS url, d.form AS form, d.date AS date", ids=doc_ids)
    return {r["id"]: r for r in rows}


def stats() -> dict:
    r = _run("MATCH (e:Entity) WITH count(e) AS n MATCH ()-[x]->() WHERE type(x) IN $t RETURN n AS entities, count(x) AS relations", t=RELATIONS)
    return r[0] if r else {"entities": 0, "relations": 0}
