"""CLI:  python ingest.py NVDA AMD --forms 10-K "DEF 14A" """
import argparse

from fingraph import pipeline

p = argparse.ArgumentParser()
p.add_argument("tickers", nargs="+")
p.add_argument("--forms", nargs="+", default=["10-K", "DEF 14A"])
p.add_argument("--max-chunks", type=int, default=40)
a = p.parse_args()
for t in a.tickers:
    print(pipeline.ingest(t, tuple(a.forms), a.max_chunks))
