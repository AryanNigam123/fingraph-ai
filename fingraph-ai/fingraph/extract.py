"""LLM-based entity & relationship extraction with grounding checks."""
import re

from . import llm

ENTITY_TYPES = ["Company", "Person", "Investor", "Subsidiary", "Industry"]
RELATIONS = [
    "FOUNDED_BY", "OWNS", "SUBSIDIARY_OF", "INVESTED_IN", "ACQUIRED",
    "OPERATES_IN", "PARTNERS_WITH", "SUPPLIES", "COMPETES_WITH",
]
FOCAL_ALIASES = {"the company", "we", "us", "our", "the registrant", "registrant", "company"}

SYSTEM = f"""You extract a financial knowledge graph from SEC filing text.
Return JSON: {{"relations":[{{"source":str,"source_type":T,"relation":R,"target":str,"target_type":T,"evidence":str}}]}}
Entity types T: {", ".join(ENTITY_TYPES)}.
Relations R (direction matters):
- FOUNDED_BY: Company -> Person
- OWNS: Company -> Subsidiary/Company it owns
- SUBSIDIARY_OF: Subsidiary -> parent Company
- INVESTED_IN: holder/Investor/Company -> Company invested in or held (e.g. a >5% beneficial owner)
- ACQUIRED: acquirer Company -> acquired Company
- OPERATES_IN: Company -> Industry
- PARTNERS_WITH: Company -> partner Company
- SUPPLIES: supplier -> customer
- COMPETES_WITH: Company -> competitor Company
Rules: only facts explicitly stated in the text; evidence is a short verbatim quote (<=200 chars);
use full proper names (the focal company is given; 'we'/'the Company' means the focal company);
skip generic or vague entities; if nothing qualifies return {{"relations":[]}}."""

_SUFFIX = re.compile(r"[,\.]?\s+(inc|incorporated|corp|corporation|co|company|ltd|limited|llc|plc|lp|n\.?v|s\.?a|holdings)\.?$", re.I)


def canonical(name: str) -> str:
    n = re.sub(r"\s+", " ", name).strip().strip(".,")
    n = re.sub(r"^the\s+", "", n, flags=re.I)
    prev = None
    while prev != n:
        prev, n = n, _SUFFIX.sub("", n).strip()
    return n


def entity_id(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", canonical(name).lower()).strip("-")


def validate(raw: list, focal: str, chunk_text: str) -> list:
    """Normalise names, enforce schema, and drop relations whose entities don't appear in the chunk."""
    low = chunk_text.lower()
    focal_c = canonical(focal)
    out = []
    for r in raw or []:
        try:
            rel = str(r["relation"]).upper().strip()
            src, tgt = str(r["source"]).strip(), str(r["target"]).strip()
        except (KeyError, TypeError):
            continue
        if rel not in RELATIONS or not src or not tgt:
            continue
        src = focal_c if src.lower() in FOCAL_ALIASES else canonical(src)
        tgt = focal_c if tgt.lower() in FOCAL_ALIASES else canonical(tgt)
        if not src or not tgt or entity_id(src) == entity_id(tgt):
            continue
        # grounding: every non-focal entity must literally appear in the source text
        if any(e != focal_c and e.lower() not in low for e in (src, tgt)):
            continue
        st = r.get("source_type") if r.get("source_type") in ENTITY_TYPES else "Company"
        tt = r.get("target_type") if r.get("target_type") in ENTITY_TYPES else "Company"
        out.append(
            {
                "source": src, "source_type": st, "relation": rel, "target": tgt, "target_type": tt,
                "evidence": str(r.get("evidence", ""))[:300],
            }
        )
    return out


def extract_relations(chunk_text: str, focal_company: str) -> list:
    user = f"Focal company: {focal_company}\n\nText:\n{chunk_text}"
    data = llm.json_chat(SYSTEM, user)
    return validate(data.get("relations", []), focal_company, chunk_text)
