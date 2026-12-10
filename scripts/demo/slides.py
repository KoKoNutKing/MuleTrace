"""HTML slide generators for MuleTrace demo videos (1280x720, self-contained offline)."""

from __future__ import annotations

import html
from pathlib import Path


def write_arch_slide(path: Path, *, subtitle_badge: str = "Relate by Neo4j Hackathon") -> Path:
    """Write an animated 16:9 architecture & problem slide showing the 3 layers in data/muletrace.rl."""
    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  :root {{
    --demo-accent: #0ea5e9;
    --bg: #0b1220;
    --panel: #111c33;
    --border: #223556;
    --text: #f8fafc;
    --muted: #94a3b8;
    --blue: #38bdf8;
    --amber: #fbbf24;
    --pink: #f472b6;
    --green: #4ade80;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1280px; height: 720px; overflow: hidden;
    background: radial-gradient(circle at 18% 15%, #162747 0%, var(--bg) 58%);
    color: var(--text);
    font-family: system-ui, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  }}
  .wrap {{
    width: 1280px; height: 615px;
    padding: 46px 56px 12px 56px;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .top {{
    display: flex; align-items: baseline; justify-content: space-between;
  }}
  .kicker {{
    font-size: 15px; font-weight: 700; letter-spacing: 0.14em; text-transform: uppercase;
    color: var(--blue);
  }}
  .badge {{
    font-size: 14px; font-weight: 600; color: #cbd5e1;
    background: rgba(56, 189, 248, 0.12); border: 1px solid rgba(56, 189, 248, 0.35);
    padding: 5px 14px; border-radius: 999px;
  }}
  h1 {{
    font-size: 46px; font-weight: 800; letter-spacing: -0.02em; line-height: 1.08;
    margin-top: 6px;
  }}
  h1 span {{ color: var(--blue); }}
  .sub {{
    font-size: 20px; color: var(--muted); margin-top: 8px;
  }}
  .store-box {{
    margin-top: 16px;
    background: rgba(17, 28, 51, 0.85);
    border: 1.5px solid var(--border);
    border-radius: 18px;
    padding: 18px 22px 20px 22px;
    box-shadow: 0 18px 40px rgba(0, 0, 0, 0.35);
  }}
  .store-header {{
    display: flex; align-items: center; justify-content: space-between;
    margin-bottom: 14px;
  }}
  .store-title {{
    font-size: 19px; font-weight: 700; color: var(--text);
    display: flex; align-items: center; gap: 10px;
  }}
  .pill {{
    font-size: 14px; font-weight: 700; padding: 3px 11px; border-radius: 999px;
    background: rgba(74, 222, 128, 0.14); color: var(--green); border: 1px solid rgba(74, 222, 128, 0.4);
  }}
  .store-meta {{ font-size: 14px; color: var(--muted); }}
  .layers {{
    display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px;
  }}
  .card {{
    background: #0e182c; border: 1px solid #24385c; border-radius: 14px;
    padding: 15px 17px;
    opacity: 0; transform: translateY(10px);
    animation: rise 0.55s ease forwards;
    animation-delay: var(--d, 0.2s);
  }}
  @keyframes rise {{ to {{ opacity: 1; transform: translateY(0); }} }}
  .card .lbl {{
    font-size: 13px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em;
    color: var(--c, var(--blue));
  }}
  .card .big {{
    font-size: 30px; font-weight: 800; margin-top: 5px; color: var(--text);
  }}
  .card .desc {{
    font-size: 14.5px; color: #cbd5e1; margin-top: 5px; line-height: 1.35;
  }}
  .bridge {{
    margin-top: 16px;
    background: linear-gradient(90deg, rgba(56,189,248,0.12), rgba(251,191,36,0.12), rgba(244,114,182,0.14), rgba(74,222,128,0.12));
    border: 1.5px solid rgba(251, 191, 36, 0.45);
    border-radius: 14px;
    padding: 14px 20px;
    display: flex; align-items: center; justify-content: space-between;
    opacity: 0; animation: rise 0.6s ease 1.0s forwards;
  }}
  .bridge-lbl {{
    font-size: 13px; font-weight: 700; letter-spacing: 0.09em; text-transform: uppercase;
    color: var(--amber); margin-bottom: 4px;
  }}
  .chain {{
    display: flex; align-items: center; gap: 10px; flex-wrap: nowrap;
    font-family: ui-monospace, "Cascadia Code", Consolas, monospace;
    font-size: 16px; font-weight: 700;
  }}
  .node {{
    padding: 6px 13px; border-radius: 9px; color: #0b1220; font-weight: 800;
  }}
  .n-chunk {{ background: #93c5fd; }}
  .n-rf {{ background: #fde047; }}
  .n-det {{ background: #f9a8d4; }}
  .n-acc {{ background: #86efac; }}
  .edge {{ color: #e2e8f0; font-size: 13px; font-weight: 600; }}
  .footnote {{
    margin-top: 10px; font-size: 13px; color: #64748b;
    display: flex; justify-content: space-between;
  }}
</style>
</head>
<body data-bg="1">
  <div class="wrap" data-ink="1">
    <div>
      <div class="top">
        <div class="kicker">MuleTrace GraphRAG · AML Investigation Assistant</div>
        <div class="badge">{html.escape(subtitle_badge)}</div>
      </div>
      <h1>Executable AML Law on <span>One Relate File</span></h1>
      <div class="sub">Unifying Vietnam AML Law, FATF typologies, and transaction graph detectors in <code>data/muletrace.rl</code></div>
    </div>

    <div class="store-box">
      <div class="store-header">
        <div class="store-title">
          <span>data/muletrace.rl</span>
          <span class="pill">18.53 MB · Single Embedded File</span>
        </div>
        <div class="store-meta">relate-db 1.6.0 · No DB server · No external vector store</div>
      </div>

      <div class="layers">
        <div class="card" style="--d:0.2s; --c:#38bdf8;">
          <div class="lbl">1 · Knowledge Layer</div>
          <div class="big">56 Chunks · 13 RedFlags</div>
          <div class="desc">VN AML Law 14/2022, SBV Decision 2345, FATF typologies · 384-d <code>chunk_vec</code> + <code>chunk_ft</code></div>
        </div>
        <div class="card" style="--d:0.5s; --c:#4ade80;">
          <div class="lbl">2 · Transaction Layer</div>
          <div class="big">49,156 SENT Edges</div>
          <div class="desc">5,000 Accounts &amp; Persons, Devices, Phones, IPs · 7 bounded Cypher detectors</div>
        </div>
        <div class="card" style="--d:0.8s; --c:#f472b6;">
          <div class="lbl">3 · Case Memory</div>
          <div class="big">Verified Findings</div>
          <div class="desc"><code>finding_vec</code> reuse · Code-verified <code>[C#]</code>, <code>[P#]</code>, <code>[S#]</code> citations</div>
        </div>
      </div>

      <div class="bridge">
        <div>
          <div class="bridge-lbl">Core Architectural Bridge</div>
          <div class="chain">
            <span class="node n-chunk">Chunk</span>
            <span class="edge">—[:DEFINES]→</span>
            <span class="node n-rf">RedFlag</span>
            <span class="edge">—[:DETECTED_BY]→</span>
            <span class="node n-det">Detector</span>
            <span class="edge">—[:FLAGGED]→</span>
            <span class="node n-acc">Account</span>
          </div>
        </div>
        <div style="text-align:right; font-size:14px; color:#e2e8f0; max-width:255px; line-height:1.35;">
          Legal text triggers Cypher detectors;<br/>fired findings cite the exact law back.
        </div>
      </div>
    </div>

    <div class="footnote">
      <span>Measured on data/muletrace.rl (seed=7 synthetic graph, zero real PII) · README.md</span>
      <span>Offline embeddings: intfloat/multilingual-e5-small</span>
    </div>
  </div>
</body>
</html>
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc, encoding="utf-8")
    return path


def write_outro_slide(path: Path, *, mode: str = "demo") -> Path:
    """Write a crisp closing slide highlighting reproducibility, metrics, and license."""
    headline = (
        "Reproducible Offline. Open Source."
        if mode == "demo"
        else "MuleTrace — Full System Walkthrough Complete"
    )
    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  :root {{
    --demo-accent: #0ea5e9;
    --bg: #0b1220;
    --text: #f8fafc;
    --muted: #94a3b8;
    --blue: #38bdf8;
    --green: #4ade80;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1280px; height: 720px; overflow: hidden;
    background: radial-gradient(circle at 80% 20%, #162747 0%, var(--bg) 60%);
    color: var(--text);
    font-family: system-ui, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  }}
  .wrap {{
    width: 1280px; height: 605px;
    padding: 58px 68px 20px 68px;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .kicker {{
    font-size: 16px; font-weight: 700; letter-spacing: 0.14em; text-transform: uppercase;
    color: var(--blue);
  }}
  h1 {{ font-size: 52px; font-weight: 800; margin-top: 10px; line-height: 1.08; }}
  .stats {{
    display: grid; grid-template-columns: repeat(3, 1fr); gap: 20px; margin-top: 26px;
  }}
  .card {{
    background: #111c33; border: 1px solid #24385c; border-radius: 16px; padding: 22px;
  }}
  .card .big {{ font-size: 38px; font-weight: 800; color: var(--green); }}
  .card .txt {{ font-size: 16px; color: #e2e8f0; margin-top: 8px; line-height: 1.35; }}
  .card .src {{ font-size: 13px; color: var(--muted); margin-top: 6px; }}
  .cmd {{
    background: #070d18; border: 1px solid #253b61; border-radius: 12px;
    padding: 16px 22px; font-family: ui-monospace, Consolas, monospace; font-size: 17px;
    color: #7dd3fc; margin-top: 22px;
  }}
  .foot {{
    font-size: 15px; color: var(--muted); display: flex; justify-content: space-between;
  }}
</style>
</head>
<body data-bg="1">
  <div class="wrap" data-ink="1">
    <div>
      <div class="kicker">MuleTrace GraphRAG · Built on Relate by Neo4j</div>
      <h1>{html.escape(headline)}</h1>
      <div class="stats">
        <div class="card">
          <div class="big">96.9%</div>
          <div class="txt">Overall context recall (+32.8pp over vector RAG)</div>
          <div class="src">25 frozen gold questions · data/eval/results.json</div>
        </div>
        <div class="card">
          <div class="big">18.53 MB</div>
          <div class="txt">Single embedded Relate store with 3 graph layers</div>
          <div class="src">data/muletrace.rl · 56 chunks · 49,156 SENT edges</div>
        </div>
        <div class="card">
          <div class="big">0 API Keys</div>
          <div class="txt">Full retrieval, detectors, citations &amp; eval run offline</div>
          <div class="src">MULETRACE_PROVIDER=none · Apache-2.0 License</div>
        </div>
      </div>
      <div class="cmd">uv sync &amp;&amp; MULETRACE_PROVIDER=none uv run streamlit run app/streamlit_app.py</div>
    </div>
    <div class="foot">
      <span>Synthetic transaction data (seed=7, zero PII) · Cached Bedrock answers for 6 sample prompts</span>
      <span>Apache-2.0</span>
    </div>
  </div>
</body>
</html>
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc, encoding="utf-8")
    return path
