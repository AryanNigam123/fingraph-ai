from fingraph import extract, metrics, parse

HTML = """<html><head><title>x</title></head><body>
<p>Item 1. Business</p><p>%s</p><p>Item 1A. Risk Factors</p><p>%s</p></body></html>""" % ("We design GPUs. " * 80, "Supply chain risk. " * 80)


def test_chunking_labels_sections():
    chunks = parse.chunk_text(parse.html_to_text(HTML), size=500, overlap=50)
    sections = {c["section"] for c in chunks}
    assert "Item 1 - Business" in sections and "Item 1A - Risk Factors" in sections
    assert all(len(c["text"]) <= 520 for c in chunks)


def test_canonical_and_ids():
    assert extract.canonical("The Vanguard Group, Inc.") == "Vanguard Group"
    assert extract.entity_id("NVIDIA Corporation") == extract.entity_id("NVIDIA Corp") == "nvidia"


def test_validate_grounding_and_schema():
    text = "We acquired Mellanox Technologies in 2020. BlackRock, Inc. holds 8% of our shares."
    raw = [
        {"source": "we", "relation": "ACQUIRED", "target": "Mellanox Technologies, Ltd.", "source_type": "Company", "target_type": "Company", "evidence": "We acquired Mellanox"},
        {"source": "BlackRock, Inc.", "relation": "INVESTED_IN", "target": "the Company", "source_type": "Investor", "target_type": "Company", "evidence": "holds 8%"},
        {"source": "we", "relation": "ACQUIRED", "target": "Hallucinated Corp", "evidence": "x"},       # not in text -> dropped
        {"source": "we", "relation": "MADE_UP", "target": "Mellanox Technologies", "evidence": "x"},    # bad relation -> dropped
    ]
    out = extract.validate(raw, "NVIDIA Corp", text)
    assert [(r["source"], r["relation"], r["target"]) for r in out] == [
        ("NVIDIA", "ACQUIRED", "Mellanox Technologies"), ("BlackRock", "INVESTED_IN", "NVIDIA")]
    assert out[1]["source_type"] == "Investor"


def _u(start, end, val, filed, form="10-K", accn="a"):
    return {"start": start, "end": end, "val": val, "filed": filed, "form": form, "accn": accn}


def test_metrics_annual_only_and_growth():
    facts = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
        _u("2022-01-01", "2022-12-31", 100, "2023-02-01"),
        _u("2023-01-01", "2023-12-31", 150, "2024-02-01"),
        _u("2023-01-01", "2023-03-31", 30, "2024-02-01"),        # quarterly -> ignored
        _u("2024-01-01", "2024-12-31", 300, "2025-02-01", form="10-Q"),  # wrong form -> ignored
    ]}}}}}
    s = metrics.parse_facts(facts)["Revenue"]
    assert [x["value"] for x in s] == [100, 150]
    assert s[1]["growth_yoy"] == 50.0
    assert metrics.fmt_usd(1.5e9) == "$1.50B"
