"""Financial metric extraction + trend analysis from SEC XBRL company facts."""
import functools
from datetime import date

from . import edgar

CONCEPTS = {
    "Revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"],
    "Gross profit": ["GrossProfit"],
    "Operating income": ["OperatingIncomeLoss"],
    "Net income": ["NetIncomeLoss"],
    "R&D expense": ["ResearchAndDevelopmentExpense"],
    "Total assets": ["Assets"],
}


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def parse_facts(facts: dict, years: int = 5) -> dict:
    """Return {metric: [{period_end, fy, value, growth_yoy, accession}]} for annual (10-K) values."""
    gaap = facts.get("facts", {}).get("us-gaap", {})
    out = {}
    for label, tags in CONCEPTS.items():
        rows = {}
        for tag in tags:  # earlier tags win for the same period; later tags fill history gaps
            units = gaap.get(tag, {}).get("units", {}).get("USD", [])
            for u in sorted(units, key=lambda x: x.get("filed", "")):
                if u.get("form") != "10-K":
                    continue
                if "start" in u and not 350 <= _days(u["start"], u["end"]) <= 380:
                    continue
                rows.setdefault(u["end"], {})[tag] = u
        series = []
        for end in sorted(rows):
            u = rows[end][next(t for t in tags if t in rows[end])]
            series.append(
                {"period_end": end, "fy": int(end[:4]), "value": u["val"], "accession": u.get("accn"), "growth_yoy": None}
            )
        series = series[-years:]
        for prev, cur in zip(series, series[1:]):
            if prev["value"]:
                cur["growth_yoy"] = round((cur["value"] - prev["value"]) / abs(prev["value"]) * 100, 1)
        if series:
            out[label] = series
    return out


@functools.lru_cache(maxsize=64)
def get_metrics(cik: int, years: int = 5) -> dict:
    return parse_facts(edgar.company_facts(cik), years)


def fmt_usd(v: float) -> str:
    a = abs(v)
    for div, suf in ((1e9, "B"), (1e6, "M")):
        if a >= div:
            return f"${v / div:,.2f}{suf}"
    return f"${v:,.0f}"
