import json
import os

import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

API = os.getenv("API_URL", "http://localhost:8000")
COLORS = {"Company": "#2563eb", "Person": "#16a34a", "Investor": "#9333ea", "Subsidiary": "#ea580c", "Industry": "#64748b"}

st.set_page_config(page_title="FinGraph AI", page_icon="🕸️", layout="wide")


def api(method, path, **kw):
    try:
        r = requests.request(method, API + path, timeout=kw.pop("timeout", 180), **kw)
        r.raise_for_status()
        return r.json()
    except requests.HTTPError as e:
        st.error(f"{e.response.status_code}: {e.response.text[:300]}")
    except Exception as e:
        st.error(f"API unreachable: {e}")


def cytoscape(data, height=560):
    els = [{"data": {"id": n["id"], "label": n["id"], "color": COLORS.get(n["type"], "#64748b"), "size": 46 if n["center"] else 30}} for n in data["nodes"]]
    els += [{"data": {"source": e["source"], "target": e["target"], "label": e["rel"], "tip": e.get("evidence") or ""}} for e in data["edges"]]
    html = f"""
    <div id="cy" style="height:{height}px;border:1px solid #e5e7eb;border-radius:8px"></div>
    <script src="https://cdnjs.cloudflare.com/ajax/libs/cytoscape/3.30.2/cytoscape.min.js"></script>
    <script>
      const cy = cytoscape({{container: document.getElementById('cy'), elements: {json.dumps(els)},
        style: [
          {{selector:'node', style:{{'background-color':'data(color)','label':'data(label)','width':'data(size)','height':'data(size)','font-size':10,'text-valign':'bottom','text-margin-y':4}}}},
          {{selector:'edge', style:{{'curve-style':'bezier','target-arrow-shape':'triangle','width':1.5,'line-color':'#94a3b8','target-arrow-color':'#94a3b8','label':'data(label)','font-size':8,'text-rotation':'autorotate'}}}}],
        layout: {{name:'cose', animate:false, nodeRepulsion: 9000}}}});
      cy.on('tap','edge', e => alert(e.target.data('label') + '\\n\\n' + e.target.data('tip')));
    </script>"""
    components.html(html, height=height + 10)


st.title("🕸️ FinGraph AI")
st.caption("Financial knowledge graph & intelligence assistant over SEC EDGAR filings")

with st.sidebar:
    st.header("Ingest a company")
    ticker = st.text_input("Ticker", placeholder="NVDA")
    forms = st.multiselect("Filings", ["10-K", "DEF 14A", "10-Q"], default=["10-K", "DEF 14A"])
    chunks = st.slider("Chunks to extract (LLM calls)", 10, 100, 40)
    if st.button("Ingest", disabled=not ticker):
        res = api("POST", "/ingest", json={"ticker": ticker, "forms": forms, "max_extract_chunks": chunks})
        if res:
            st.session_state["job"] = res["job_id"]
    if "job" in st.session_state:
        if st.button("Refresh status"):
            pass
        j = api("GET", f"/jobs/{st.session_state['job']}")
        if j:
            st.write(f"**{j['ticker']}**: {j['status']}")
            st.code("\n".join(j["log"][-8:]) or "...")
            if j.get("error"):
                st.error(j["error"])
    s = api("GET", "/stats")
    if s:
        st.metric("Entities", s["entities"])
        st.metric("Relationships", s["relations"])

t_ask, t_graph, t_path, t_fin = st.tabs(["💬 Ask", "🕸️ Graph explorer", "🔗 Connection finder", "📈 Financials"])

with t_ask:
    examples = ["Who are NVIDIA's major shareholders?", "What risks does NVIDIA highlight in its latest 10-K?", "Compare NVIDIA and AMD revenue growth", "Which companies has NVIDIA acquired?"]
    q = st.text_input("Question", value=st.session_state.get("q", ""), placeholder="Ask about relationships, risks or financials...")
    st.caption("Try: " + " · ".join(examples))
    if st.button("Investigate", type="primary", disabled=not q):
        with st.spinner("Routing → retrieving (graph + vectors + metrics) → answering → verifying..."):
            res = api("POST", "/ask", json={"question": q})
        if res:
            c = res["confidence"] or 0
            st.progress(c, text=f"Verification confidence: {c:.0%}")
            st.markdown(res["answer"])
            if res.get("unsupported"):
                st.warning("Unverified claims: " + "; ".join(res["unsupported"]))
            with st.expander("Sources"):
                for s in res["sources"]:
                    link = f" — [filing]({s['url']})" if s.get("url") else ""
                    st.markdown(f"**[{s['id']}]** {s['title']}{link}\n\n> {s['snippet']}")
            with st.expander("Agent trace"):
                st.code("\n".join(res["trace"]))

with t_graph:
    c1, c2 = st.columns([3, 1])
    name = c1.text_input("Entity", placeholder="NVIDIA", key="gname")
    depth = c2.selectbox("Hops", [1, 2, 3], index=0)
    if name:
        data = api("GET", f"/graph/{name}", params={"depth": depth})
        if data:
            cytoscape(data)
            st.caption("Click an edge to see its evidence quote. " + " ".join(f"<span style='color:{c}'>●</span> {t}" for t, c in COLORS.items()), unsafe_allow_html=True)
            st.dataframe(pd.DataFrame(data["edges"]), use_container_width=True)

with t_path:
    c1, c2 = st.columns(2)
    a, b = c1.text_input("From", placeholder="NVIDIA"), c2.text_input("To", placeholder="AMD")
    if a and b:
        p = api("GET", "/path", params={"a": a, "b": b})
        if p:
            st.success(" → ".join(p["nodes"]))
            for e in p["edges"]:
                st.markdown(f"**{e['source']}** `{e['rel']}` **{e['target']}**  \n> {e.get('evidence') or ''}")

with t_fin:
    tick = st.text_input("Tickers (comma separated)", value="NVDA, AMD")
    metric = st.selectbox("Metric", ["Revenue", "Gross profit", "Operating income", "Net income", "R&D expense", "Total assets"])
    frames = {}
    for t in [x.strip() for x in tick.split(",") if x.strip()]:
        m = api("GET", f"/metrics/{t}")
        if m and metric in m["metrics"]:
            s = pd.DataFrame(m["metrics"][metric])
            frames[m["company"]["ticker"]] = s.set_index("period_end")["value"] / 1e9
            st.write(f"**{m['company']['name']}** — YoY growth %")
            st.dataframe(s[["period_end", "value", "growth_yoy"]], use_container_width=True)
    if frames:
        st.line_chart(pd.DataFrame(frames), y_label=f"{metric} (USD billions)")
        if len(frames) > 1 and st.button("Ask AI to compare these"):
            st.session_state["q"] = f"Compare {' and '.join(frames)} on {metric.lower()} and financial performance"
            st.info("Question loaded - switch to the Ask tab and press Investigate.")
