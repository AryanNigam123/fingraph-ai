"""Thin client for SEC EDGAR (company lookup, filings, XBRL company facts)."""
import functools
import time

import requests

from .config import settings

_session = requests.Session()


def _get(url: str) -> requests.Response:
    time.sleep(0.12)  # SEC fair-access limit is 10 req/s
    r = _session.get(
        url,
        headers={"User-Agent": settings.sec_user_agent, "Accept-Encoding": "gzip, deflate"},
        timeout=60,
    )
    r.raise_for_status()
    return r


@functools.lru_cache(maxsize=1)
def _tickers() -> list:
    return list(_get("https://www.sec.gov/files/company_tickers.json").json().values())


def resolve(query: str) -> dict:
    """Resolve a ticker or company name to {cik, ticker, name}."""
    q = query.strip().lower()
    rows = _tickers()
    hit = next((r for r in rows if r["ticker"].lower() == q), None)
    if hit is None:
        cands = [r for r in rows if q in r["title"].lower()]
        if not cands:
            raise ValueError(f"No SEC-registered company found for '{query}'")
        hit = min(cands, key=lambda r: len(r["title"]))
    return {"cik": int(hit["cik_str"]), "ticker": hit["ticker"], "name": hit["title"]}


def filings(cik: int, form: str = "10-K", n: int = 1) -> list:
    data = _get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json").json()
    recent = data["filings"]["recent"]
    out = []
    for i, f in enumerate(recent["form"]):
        if f == form:
            acc = recent["accessionNumber"][i]
            doc = recent["primaryDocument"][i]
            out.append(
                {
                    "form": f,
                    "accession": acc,
                    "date": recent["filingDate"][i],
                    "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{doc}",
                }
            )
            if len(out) >= n:
                break
    return out


def fetch_document(url: str) -> str:
    return _get(url).text


@functools.lru_cache(maxsize=64)
def company_facts(cik: int) -> dict:
    return _get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json").json()
