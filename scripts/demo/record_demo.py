"""Record and assemble MuleTrace English narrated videos (Walkthrough + Hackathon Demo).

Usage:
  1. Synthesize / cache TTS clips (requires network for edge-tts):
       .venv\\Scripts\\python.exe scripts/demo/record_demo.py --tts-only
  2. Record, assemble, verify overlaps, and build contact sheets:
       .venv\\Scripts\\python.exe scripts/demo/record_demo.py --target both
  3. Re-record specific segment(s) and re-assemble:
       .venv\\Scripts\\python.exe scripts/demo/record_demo.py --target demo --only D03_inspector_and_graph
  4. Re-assemble + QA from existing segments:
       .venv\\Scripts\\python.exe scripts/demo/record_demo.py --target both --assemble-only
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_OUT = REPO_ROOT / "demo" / "out"
TTS_CACHE = DEMO_OUT / "tts_cache"
SEG_DIR = DEMO_OUT / "segments"
SLIDE_DIR = DEMO_OUT / "slides"

# Locate mvp-demo kit (demo_kit.py + overlay.js)
_KIT_CANDIDATES = [
    Path(os.environ["DEMO_KIT_DIR"]) if os.environ.get("DEMO_KIT_DIR") else None,
    Path.home() / ".agents" / "skills" / "mvp-demo" / "scripts",
]
for _cand in _KIT_CANDIDATES:
    if _cand and (_cand / "demo_kit.py").exists():
        if str(_cand) not in sys.path:
            sys.path.insert(0, str(_cand))
        break
else:
    raise SystemExit("Could not find mvp-demo/scripts/demo_kit.py. Set DEMO_KIT_DIR.")

import demo_kit as K  # noqa: E402
from slides import write_arch_slide, write_outro_slide  # noqa: E402

# ---------------------------------------------------------------------------
# Voice & subtitle display mappings
# ---------------------------------------------------------------------------
VOICE = "en-US-AndrewMultilingualNeural"
RATE = "+0%"

K.DISPLAY[:] = [
    (r"\bRed Flag, detected by, Detector\b", "(RedFlag)-[:DETECTED_BY]->(Detector)"),
    (r"\bGraph R A G\b", "GraphRAG"),
    (r"\bA M L\b", "AML"),
    (r"\bR R F\b", "RRF"),
    (r"\bF A T F\b", "FATF"),
    (r"\bL L M\b", "LLM"),
    (r"\bA P I\b", "API"),
    (r"\bI P\b", "IP"),
    (r"\bA C C Struct zero one\b", "ACC-STRUCT-01"),
    (r"\bA C C Struct zero two\b", "ACC-STRUCT-02"),
    (r"\bStruct zero two\b", "ACC-STRUCT-02"),
    (r"\bStruct Source zero one\b", "ACC-STRUCT-SRC-01"),
    (r"\bA C C Pass zero one\b", "ACC-PASS-01"),
    (r"\bA C C Shared zero two\b", "ACC-SHARED-02"),
    (r"\bA C C Cycle zero one\b", "ACC-CYC-01"),
    (r"\bFanout zero one\b", "ACC-FANOUT-01"),
    (r"\bFanin zero one\b", "ACC-FANIN-01"),
    (r"\bA C C Clean zero one\b", "ACC-CLEAN-01"),
    (r"\bvictim zero two\b", "ACC-VIC-02"),
    (r"\bDev Mule zero one\b", "DEV-MULE-01"),
    (r"\bR F Pass\b", "RF-PASS"),
    (r"\bV zero three\b", "V-03"),
    (r"\brelate dot viz\b", "relate.viz"),
    (r"\bneo four j viz\b", "neo4j-viz"),
    (r"\bNetwork X\b", "networkx"),
    (r"\bMultilingual E five\b", "multilingual-e5"),
    (r"\bmultilingual E five\b", "multilingual-e5"),
    (r"\beighteen point five megabyte\b", "18.53 MB"),
    (r"\bthirty-eight point seven five million dong\b", "38,750,000 VND"),
    (r"\bten million dong\b", "10M VND"),
    (r"\bninety-six point nine percent\b", "96.9%"),
    (r"\bsixty-four point one percent\b", "64.1%"),
    (r"\bthirty-two point eight percentage point\b", "+32.8pp"),
    (r"\bthirty-two point eight points\b", "+32.8pp"),
    (r"\bone hundred percent\b", "100%"),
    (r"\bzero point five seven four five\b", "0.5745"),
    (r"\bApache two point zero\b", "Apache-2.0"),
    (r"\bstat S one\b", "stat [S1]"),
    (r"\bpath P one\b", "path [P1]"),
    (r"\bpaths P one through P four\b", "paths [P1]–[P4]"),
    (r"\bArticle twenty-eight Clause two\b", "Article 28 Clause 2"),
    (r"\bArticle twenty-eight\b", "Article 28"),
    (r"\bArticle nine Clause two C\b", "Article 9 Clause 2(c)"),
    (r"\bDecision twenty-three forty-five\b", "Decision 2345/QD-NHNN"),
    (r"\bone zero three dot two hundred dot ten dot fifty-five\b", "103.200.10.55"),
]

# ---------------------------------------------------------------------------
# Narration scripts (exact match to demo/out/storyboard.md)
# ---------------------------------------------------------------------------
WALKTHROUGH_NARRATION: dict[str, str] = {
    "w01_intro": (
        "A M L investigators work across two disconnected worlds: legal rules in documents, and money "
        "flows in graphs. MuleTrace unifies both in one eighteen point five megabyte Relate file: "
        "fifty-six chunks, forty-nine thousand transfers, and case memory, linked by Red Flag, "
        "detected by, Detector."
    ),
    "w02_vec": (
        "Let's test Use Case One on account A C C Struct zero one. First, with plain vector search. "
        "It retrieves structuring rules from text, but has zero visibility into the transaction graph."
    ),
    "w02_graph": (
        "Now switch to Graph R A G with our cached Bedrock answer. MuleTrace executes the structuring "
        "Cypher detector directly on Relate, catches four near-threshold transfers totaling "
        "thirty-eight point seven five million dong, and cites both stat S one and Vietnam A M L Law "
        "Article twenty-eight Clause two, with zero unverified claims."
    ),
    "w03_steps": (
        "Open the Retrieval Inspector to see all eight steps live. Analyze detects mixed intent and "
        "A C C Struct zero one. Seed runs hybrid vector and full-text search. Expand Knowledge maps "
        "chunks to red flags and detectors. Detectors runs seven Cypher checks, firing structuring. "
        "Reverse cites twenty-one legal chunks, Fuse ranks them with R R F, Generate writes the "
        "answer, and Check verifies every citation and account ID in code."
    ),
    "w03_bridge": (
        "Below the table, the bridge graph traces the exact path from Chunk to Red Flag, Detector, "
        "and Account."
    ),
    "w04_viz": (
        "The Graph tab renders the evidence subgraph via relate dot viz and neo four j viz. Zoom to "
        "fit centers Struct Source zero one and victim zero two feeding A C C Struct zero one. Below, "
        "Network X PageRank ranks A C C Struct zero one first at zero point five seven four five."
    ),
    "w05_chat": (
        "Use Case Two traces stolen funds across multiple hops. Asking where victim V zero three's "
        "money went triggers forward fund tracing and the scatter-gather detector. Funds move from "
        "victim three to scatter source, split across three mid-layer mules, and re-collect at "
        "scatter collector one, citing paths P one through P four."
    ),
    "w05_graph": (
        "On the Graph tab, Zoom to fit reveals the full diamond scatter-gather topology."
    ),
    "w06_uc3": (
        "Use Case Three starts with no account ID at all: What is structuring, and does anyone in the "
        "data do it? Retrieved legal chunks trigger a global graph scan that automatically surfaces "
        "A C C Struct zero one and Struct zero two."
    ),
    "w06_uc4": (
        "Use Case Four checks rapid pass-through layering on A C C Pass zero one. Relate's temporal "
        "Cypher catches funds exiting within minutes, citing path P one, red flag R F Pass, and the "
        "F A T F money mule typology."
    ),
    "w07_uc5": (
        "Use Case Five uncovers coordinated mule networks on A C C Shared zero two. Shared device "
        "Dev Mule zero one and shared I P one zero three dot two hundred dot ten dot fifty-five "
        "trigger customer due diligence under Article nine Clause two C."
    ),
    "w07_uc6": (
        "Turning L L M generation off proves all remaining Cypher detectors run completely offline in "
        "template mode. Use Case Six catches a three-hop circular flow on A C C Cycle zero one, rapid "
        "fan-out dispersion on Fanout zero one, and fan-in consolidation on Fanin zero one: all seven "
        "detectors live with zero A P I keys."
    ),
    "w08_uc7": (
        "Use Case Seven shows bilingual Vietnamese support on A C C Struct zero two. Multilingual "
        "E five embeddings and Relate full-text search handle diacritics, citing Article twenty-eight "
        "Clause two while keeping State Bank Decision twenty-three forty-five's ten million dong "
        "biometric rule distinct from the A M L Law."
    ),
    "w08_uc8": (
        "Finally, Use Case Eight tests negative control A C C Clean zero one. Switching to the "
        "Retrieval Inspector confirms fired equals empty: zero false alarms and zero hallucinated "
        "paths."
    ),
    "w09_eval": (
        "On Eval, across twenty-five frozen gold questions, Graph R A G reaches ninety-six point nine "
        "percent recall versus sixty-four point one percent for vector, a thirty-two point eight "
        "percentage point gain, with one hundred percent on data queries. On pure knowledge "
        "questions, hybrid matches one hundred percent faster at seventy milliseconds."
    ),
    "w09_outro": (
        "Every investigation exports to Markdown in one click, and the entire repo reproduces offline "
        "under Apache two point zero."
    ),
}

DEMO_NARRATION: dict[str, str] = {
    "d01_hook": (
        "MuleTrace unifies A M L law and transaction graphs inside one eighteen point five megabyte "
        "Relate file: fifty-six legal chunks and forty-nine thousand transfers, bridged by Red Flag, "
        "detected by, Detector."
    ),
    "d02_vec": (
        "Ask about A C C Struct zero one with plain vector search: it finds legal text, but misses "
        "the transactions."
    ),
    "d02_graph": (
        "Switch to Graph R A G: Relate runs the structuring Cypher detector, catches four "
        "near-threshold transfers totaling thirty-eight point seven five million dong, and cites "
        "stat S one plus Vietnam A M L Law Article twenty-eight, with zero unverified claims."
    ),
    "d03_insp": (
        "The Retrieval Inspector proves all eight steps: hybrid seed, knowledge expansion to seven "
        "detectors, reverse legal lookup, R R F fusion, code-checked citations, and the Chunk to "
        "Account bridge graph."
    ),
    "d03_graph": (
        "The Graph tab renders the subgraph via relate dot viz and ranks A C C Struct zero one first "
        "by PageRank."
    ),
    "d04_v03": (
        "For victim V zero three, multi-hop tracing reveals a scatter-gather diamond through three "
        "mules to collector one."
    ),
    "d04_clean": (
        "On clean account A C C Clean zero one, the Inspector shows zero detectors fired: no false "
        "alarms, no hallucinations."
    ),
    "d05_eval": (
        "Across twenty-five gold questions, Graph R A G hits ninety-six point nine percent recall "
        "versus sixty-four point one percent for vector, plus thirty-two point eight points, while "
        "hybrid stays faster on pure text. Everything runs offline under Apache two point zero."
    ),
}

ALL_NARRATION = {**WALKTHROUGH_NARRATION, **DEMO_NARRATION}

# ---------------------------------------------------------------------------
# Camera-ready recording-only CSS & DOM annotations (injected via Playwright)
# ---------------------------------------------------------------------------
CAMERA_INIT_JS = r"""
(() => {
  const apply = () => {
    if (!document.documentElement || !document.head) return;
    if (window.self !== window.top) {
      if (!document.getElementById('muletrace-iframe-hide')) {
        const hs = document.createElement('style');
        hs.id = 'muletrace-iframe-hide';
        hs.textContent = '#demo-chip, #demo-sub, #demo-cur { display: none !important; }';
        document.head.appendChild(hs);
      }
      return;
    }
    document.documentElement.style.setProperty('--demo-accent', '#0284c7');
    if (!document.getElementById('muletrace-rec-style')) {
      const s = document.createElement('style');
      s.id = 'muletrace-rec-style';
      s.textContent = `
        header[data-testid="stHeader"] { display: none !important; }
        [data-testid="stToolbar"] { display: none !important; }
        footer { display: none !important; }
        .stMainBlockContainer, [data-testid="stMainBlockContainer"] {
          padding-top: 2.6rem !important;
          padding-bottom: 120px !important;
          padding-left: 2.2rem !important;
          padding-right: 2.2rem !important;
          max-width: 1240px !important;
        }
        h1 { font-size: 2.0rem !important; margin-bottom: 0.15rem !important; padding-top: 0 !important; }
        [data-testid="stGraphVizChart"] svg {
          max-height: 430px !important;
          width: 100% !important;
          height: auto !important;
        }
        #demo-chip {
          font-size: 16px !important;
          padding: 5px 16px !important;
          top: 8px !important;
          box-shadow: 0 4px 14px rgba(2, 132, 199, 0.35) !important;
        }
        #demo-sub {
          font-size: 21px !important;
          line-height: 1.28 !important;
          padding: 7px 18px !important;
          max-width: 1100px !important;
          border-radius: 10px !important;
          background: rgba(11, 18, 32, 0.88) !important;
          box-shadow: 0 6px 20px rgba(0, 0, 0, 0.35) !important;
        }
      `;
      document.head.appendChild(s);
    }
    const bgSels = [
      '[data-testid="stApp"]',
      '[data-testid="stAppViewContainer"]',
      '[data-testid="stMain"]',
      '[data-testid="stMainBlockContainer"]',
      '[data-testid="stVerticalBlock"]',
    ];
    for (const sel of bgSels) {
      document.querySelectorAll(sel).forEach((el) => el.setAttribute('data-bg', '1'));
    }
    const inkSels = [
      '[data-testid="stChatMessage"]',
      '[data-testid="stDataFrame"]',
      '[data-testid="stGraphVizChart"]',
      'iframe',
      '[data-testid="stExpander"]',
    ];
    for (const sel of inkSels) {
      document.querySelectorAll(sel).forEach((el) => el.setAttribute('data-ink', '1'));
    }
  };
  window.addEventListener('DOMContentLoaded', apply);
  setInterval(apply, 350);
})();
"""


# ---------------------------------------------------------------------------
# Streamlit lifecycle + warm-up
# ---------------------------------------------------------------------------
class StreamlitServer:
    def __init__(self) -> None:
        self.port = self._free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.proc: subprocess.Popen[str] | None = None
        self.log_fh = None

    @staticmethod
    def _free_port() -> int:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return int(s.getsockname()[1])

    def __enter__(self) -> StreamlitServer:
        st_home = DEMO_OUT / ".st_home"
        (st_home / ".streamlit").mkdir(parents=True, exist_ok=True)
        (st_home / ".streamlit" / "credentials.toml").write_text(
            '[general]\nemail = ""\n', encoding="utf-8"
        )
        env = os.environ.copy()
        env["MULETRACE_PROVIDER"] = "none"
        env["HF_HUB_OFFLINE"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["STREAMLIT_BROWSER_GATHER_USAGE_STATS"] = "false"
        env["USERPROFILE"] = str(st_home)
        env["HOME"] = str(st_home)

        DEMO_OUT.mkdir(parents=True, exist_ok=True)
        self.log_fh = open(DEMO_OUT / "streamlit_record.log", "w", encoding="utf-8")
        st_exe = REPO_ROOT / ".venv" / "Scripts" / "streamlit.exe"
        self.proc = subprocess.Popen(
            [
                str(st_exe),
                "run",
                str(REPO_ROOT / "app" / "streamlit_app.py"),
                "--server.headless",
                "true",
                "--server.address",
                "127.0.0.1",
                "--server.port",
                str(self.port),
                "--browser.gatherUsageStats",
                "false",
            ],
            cwd=str(REPO_ROOT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=self.log_fh,
            stderr=subprocess.STDOUT,
            text=True,
        )
        for _ in range(80):
            if self.proc.poll() is not None:
                raise RuntimeError(f"Streamlit exited early with code {self.proc.returncode}")
            try:
                with urllib.request.urlopen(f"{self.base_url}/_stcore/health", timeout=2) as r:
                    if r.status == 200:
                        print(f"[streamlit] healthy at {self.base_url}", flush=True)
                        return self
            except Exception:
                time.sleep(0.4)
        raise RuntimeError("Streamlit failed to become healthy")

    def warmup(self) -> None:
        """Run one off-camera query so @st.cache_resource loads Relate + multilingual-e5-small."""
        from playwright.sync_api import sync_playwright

        print("[streamlit] warming up Relate store and E5Embedder off-camera...", flush=True)
        t0 = time.monotonic()
        with sync_playwright() as pw:
            browser = K.launch(pw, headless=True)
            ctx = browser.new_context(viewport={"width": 1280, "height": 720})
            page = ctx.new_page()
            page.goto(self.base_url, wait_until="domcontentloaded")
            page.wait_for_selector('[data-testid="stAppViewContainer"]', timeout=25000)
            wait_idle(page, 1000)
            ask_sample(page, 0)
            ctx.close()
            browser.close()
        print(f"[streamlit] warm-up complete in {time.monotonic() - t0:.1f}s", flush=True)

    def __exit__(self, *_exc) -> None:
        if self.proc is not None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=6)
            except Exception:
                self.proc.kill()
        if self.log_fh is not None:
            self.log_fh.close()
        print("[streamlit] stopped cleanly", flush=True)


# ---------------------------------------------------------------------------
# Streamlit Playwright UI helpers
# ---------------------------------------------------------------------------
def wait_idle(page, settle_ms: int = 500) -> None:
    page.wait_for_timeout(350)
    deadline = time.monotonic() + 60.0
    while time.monotonic() < deadline:
        running = page.locator('[data-testid="stStatusWidget"]').count()
        if running == 0:
            break
        page.wait_for_timeout(200)
    page.wait_for_timeout(settle_ms)


def open_app(seg: K.Segment, base_url: str) -> None:
    seg.page.goto(base_url, wait_until="domcontentloaded")
    seg.page.wait_for_selector('[data-testid="stAppViewContainer"]', timeout=25000)
    wait_idle(seg.page, 900)


def select_retriever(page, name: str) -> None:
    page.locator('[data-testid="stRadio"] label').filter(has_text=name).first.click()
    wait_idle(page, 500)


def set_llm_toggle(page, desired: bool) -> None:
    chk = page.locator('[data-testid="stCheckbox"] input[type="checkbox"]').first
    cur = chk.is_checked()
    if cur != desired:
        page.locator('[data-testid="stCheckbox"] label').first.click()
        wait_idle(page, 500)


def clear_sample(page) -> None:
    clr = page.locator('[data-testid="stSelectbox"] button[aria-label="Clear value"]')
    if clr.count() > 0:
        clr.first.click()
        wait_idle(page, 350)


def ask_sample(page, index: int) -> None:
    sel = page.locator('[data-testid="stSelectbox"] input').first
    sel.click()
    page.wait_for_timeout(350)
    page.locator('[role="option"]').nth(index).click()
    page.wait_for_selector('[data-testid="stChatMessage"]', timeout=60000)
    wait_idle(page, 700)


def ask_typed(page, question: str) -> None:
    clear_sample(page)
    ta = page.locator('[data-testid="stChatInputTextArea"]').first
    ta.scroll_into_view_if_needed()
    ta.click()
    ta.fill(question)
    page.wait_for_timeout(200)
    ta.press("Enter")
    wait_idle(page, 900)
    page.wait_for_selector('[data-testid="stChatMessage"]', timeout=60000)
    wait_idle(page, 600)


def switch_tab(page, name: str) -> None:
    scroll_to(page, 0, smooth=False)
    page.wait_for_timeout(150)
    page.get_by_role("tab", name=name, exact=True).click()
    wait_idle(page, 600)


def scroll_to(page, y: int, *, smooth: bool = True) -> None:
    beh = "smooth" if smooth else "instant"
    page.evaluate(
        f"""() => {{
          window.scrollTo({{top: {y}, behavior: '{beh}'}});
          document.querySelectorAll('[data-testid="stMain"], section.main, [data-testid="stAppViewContainer"]').forEach((el) => {{
            if (el.scrollHeight > el.clientHeight) el.scrollTo({{top: {y}, behavior: '{beh}'}});
          }});
        }}"""
    )
    page.wait_for_timeout(450 if smooth else 150)


def scroll_el_to_top(page, selector: str, offset: int = 45) -> None:
    page.evaluate(
        """([sel, off]) => {
          const el = document.querySelector(sel);
          if (!el) return;
          const scroller = el.closest('[data-testid="stMain"], section.main, [data-testid="stAppViewContainer"]') || document.documentElement;
          const er = el.getBoundingClientRect();
          const sr = scroller === document.documentElement ? {top: 0} : scroller.getBoundingClientRect();
          const target = Math.max(0, scroller.scrollTop + (er.top - sr.top) - off);
          scroller.scrollTo({top: target, behavior: 'smooth'});
        }""",
        [selector, offset],
    )
    page.wait_for_timeout(500)


def expand_citation(page, code_tag: str) -> None:
    exps = page.locator('[data-testid="stExpander"] summary').filter(has_text=code_tag)
    if exps.count() > 0:
        exps.first.click()
        page.wait_for_timeout(450)
        scroll_to(page, 310)


def fit_relate_graph(page, *, zoom_out_clicks: int = 1) -> None:
    """Ensure the relate.viz iframe is in view, click Zoom to fit twice, and dismiss tooltip."""
    scroll_to(page, 85, smooth=False)
    page.wait_for_timeout(1100)
    for _attempt in range(12):
        for fr in page.frames:
            try:
                ztf = fr.locator('button[aria-label="Zoom to fit"]')
                if ztf.count() > 0:
                    ztf.first.click()
                    page.wait_for_timeout(550)
                    ztf.first.click()
                    page.wait_for_timeout(450)
                    zout = fr.locator('button[aria-label="Zoom out"]')
                    for _ in range(zoom_out_clicks):
                        if zout.count() > 0:
                            zout.first.click()
                            page.wait_for_timeout(250)
                    # Move mouse away from toolbar so dark hover tooltip clears
                    page.mouse.move(640, 85)
                    page.wait_for_timeout(450)
                    return
            except Exception:
                continue
        page.wait_for_timeout(350)


# ---------------------------------------------------------------------------
# Walkthrough segments (S01 .. S09)
# ---------------------------------------------------------------------------
def make_walkthrough_segments(
    base_url: str, arch_slide: Path, outro_slide: Path
) -> list[tuple[str, Callable[[K.Segment], None]]]:
    def s01_title_arch(seg: K.Segment) -> None:
        seg.page.goto(arch_slide.resolve().as_uri(), wait_until="domcontentloaded")
        seg.page.wait_for_timeout(400)
        seg.trim_start()
        seg.chip("MuleTrace · Single-File Relate GraphRAG")
        seg.beat("w01_intro")
        seg.finish(tail=0.35)
        seg.hold(1.1)
        seg.end_here()

    def s02_uc1_vector_vs_graph(seg: K.Segment) -> None:
        open_app(seg, base_url)
        select_retriever(seg.page, "vector")
        set_llm_toggle(seg.page, False)
        ask_sample(seg.page, 0)
        scroll_to(seg.page, 180)
        seg.trim_start()

        seg.chip("UC1 · Plain Vector Search (Text Only)")
        seg.beat("w02_vec")
        seg.finish(tail=0.3)
        seg.hold(0.9)

        t = seg.now()
        scroll_to(seg.page, 0, smooth=False)
        select_retriever(seg.page, "graph")
        set_llm_toggle(seg.page, True)
        wait_idle(seg.page, 700)
        scroll_to(seg.page, 210)
        seg.fast_forward(t, to=0.7)

        seg.chip("UC1 · GraphRAG + Cached Bedrock Answer")
        seg.beat("w02_graph")
        seg.on_words([("stat", lambda: expand_citation(seg.page, "[S1]"))])
        seg.finish(tail=0.35)
        seg.hold(1.2)
        seg.end_here()

    def s03_inspector_pipeline(seg: K.Segment) -> None:
        open_app(seg, base_url)
        set_llm_toggle(seg.page, True)
        ask_sample(seg.page, 0)
        switch_tab(seg.page, "Retrieval inspector")
        scroll_to(seg.page, 95)
        seg.trim_start()

        seg.chip("8-Step Retrieval Pipeline Trace")
        seg.beat("w03_steps")
        seg.finish(tail=0.3)
        seg.hold(0.9)

        t = seg.now()
        scroll_el_to_top(seg.page, '[data-testid="stGraphVizChart"]', offset=95)
        seg.fast_forward(t, to=0.5)

        seg.chip("Bridge: Chunk → RedFlag → Detector → Account")
        seg.beat("w03_bridge")
        seg.finish(tail=0.35)
        seg.hold(1.2)
        seg.end_here()

    def s04_graph_viz(seg: K.Segment) -> None:
        open_app(seg, base_url)
        set_llm_toggle(seg.page, True)
        ask_sample(seg.page, 0)
        switch_tab(seg.page, "Graph")
        fit_relate_graph(seg.page, zoom_out_clicks=1)
        seg.trim_start()

        seg.chip("Relate Subgraph (relate.viz) + PageRank")
        seg.beat("w04_viz")
        seg.on_words([("PageRank", lambda: scroll_to(seg.page, 380))])
        seg.finish(tail=0.35)
        seg.hold(1.2)
        seg.end_here()

    def s05_uc2_victim_trace(seg: K.Segment) -> None:
        open_app(seg, base_url)
        set_llm_toggle(seg.page, True)
        ask_sample(seg.page, 1)  # V-03
        scroll_to(seg.page, 210)
        seg.trim_start()

        seg.chip("UC2 · Victim V-03 Multi-Hop Scatter-Gather")
        seg.beat("w05_chat")
        seg.finish(tail=0.3)
        seg.hold(0.9)

        t = seg.now()
        switch_tab(seg.page, "Graph")
        fit_relate_graph(seg.page, zoom_out_clicks=1)
        seg.fast_forward(t, to=0.6)

        seg.chip("UC2 · Scatter-Gather Diamond in relate.viz")
        seg.beat("w05_graph")
        seg.finish(tail=0.35)
        seg.hold(1.2)
        seg.end_here()

    def s06_uc3_global_and_uc4_pass(seg: K.Segment) -> None:
        open_app(seg, base_url)
        set_llm_toggle(seg.page, True)
        ask_sample(seg.page, 2)  # Global structuring scan
        scroll_to(seg.page, 210)
        seg.trim_start()

        seg.chip("UC3 · Text-Triggered Global Graph Scan")
        seg.beat("w06_uc3")
        seg.finish(tail=0.3)
        seg.hold(0.9)

        t = seg.now()
        scroll_to(seg.page, 0, smooth=False)
        ask_sample(seg.page, 3)  # ACC-PASS-01
        scroll_to(seg.page, 210)
        seg.fast_forward(t, to=0.6)

        seg.chip("UC4 · Rapid Pass-Through (ACC-PASS-01)")
        seg.beat("w06_uc4")
        seg.finish(tail=0.35)
        seg.hold(1.2)
        seg.end_here()

    def s07_uc5_shared_and_uc6_detectors(seg: K.Segment) -> None:
        open_app(seg, base_url)
        set_llm_toggle(seg.page, True)
        ask_sample(seg.page, 4)  # ACC-SHARED-02
        scroll_to(seg.page, 210)
        seg.trim_start()

        seg.chip("UC5 · Shared Device & IP Network (Article 9)")
        seg.beat("w07_uc5")
        seg.finish(tail=0.3)
        seg.hold(0.9)

        # Transition off-voice to template mode and load ACC-CYC-01 first
        t = seg.now()
        scroll_to(seg.page, 0, smooth=False)
        set_llm_toggle(seg.page, False)
        ask_typed(seg.page, "Is account ACC-CYC-01 part of a circular money flow?")
        scroll_to(seg.page, 220)
        seg.fast_forward(t, to=0.7)

        seg.chip("UC6 · Offline Template Mode (Cycle · Fan-Out · Fan-In)")
        seg.beat("w07_uc6")
        seg.on_words(
            [
                (
                    "fan-out",
                    lambda: (
                        ask_typed(
                            seg.page,
                            "Does account ACC-FANOUT-01 disperse funds to unusually many counterparties?",
                        ),
                        scroll_to(seg.page, 220),
                    ),
                ),
                (
                    "fan-in",
                    lambda: (
                        ask_typed(
                            seg.page,
                            "Which senders consolidated funds into account ACC-FANIN-01 in a short window?",
                        ),
                        scroll_to(seg.page, 220),
                    ),
                ),
            ]
        )
        seg.finish(tail=0.35)
        seg.hold(1.2)
        seg.end_here()

    def s08_uc7_vn_and_uc8_clean(seg: K.Segment) -> None:
        open_app(seg, base_url)
        set_llm_toggle(seg.page, True)
        ask_sample(seg.page, 5)  # Vietnamese ACC-STRUCT-02
        scroll_to(seg.page, 210)
        seg.trim_start()

        seg.chip("UC7 · Bilingual Vietnamese + SBV vs AML Law")
        seg.beat("w08_uc7")
        seg.finish(tail=0.3)
        seg.hold(0.9)

        t = seg.now()
        scroll_to(seg.page, 0, smooth=False)
        set_llm_toggle(seg.page, False)
        ask_typed(
            seg.page,
            "Does account ACC-CLEAN-01 show signs of money laundering, and under which rule?",
        )
        switch_tab(seg.page, "Retrieval inspector")
        scroll_to(seg.page, 95)
        seg.fast_forward(t, to=0.7)

        seg.chip("UC8 · Negative Control ACC-CLEAN-01 (fired=[])")
        seg.beat("w08_uc8")
        seg.finish(tail=0.35)
        seg.hold(1.2)
        seg.end_here()

    def s09_eval_and_wrap(seg: K.Segment) -> None:
        open_app(seg, base_url)
        set_llm_toggle(seg.page, True)
        ask_sample(seg.page, 0)
        switch_tab(seg.page, "Eval")
        scroll_to(seg.page, 95)
        seg.trim_start()

        seg.chip("Eval · 25 Gold Questions (96.9% vs 64.1%)")
        seg.beat("w09_eval")
        seg.on_words([("knowledge", lambda: scroll_to(seg.page, 310))])
        seg.finish(tail=0.3)
        seg.hold(0.9)

        t = seg.now()
        switch_tab(seg.page, "Chat")
        scroll_el_to_top(seg.page, '[data-testid="stDownloadButton"]', offset=320)
        seg.fast_forward(t, to=0.5)

        seg.chip("Export Markdown Report · Apache-2.0")
        seg.beat("w09_outro")
        seg.on_words(
            [
                (
                    "entire",
                    lambda: seg.page.goto(
                        outro_slide.resolve().as_uri(), wait_until="domcontentloaded"
                    ),
                )
            ]
        )
        seg.finish(tail=0.4)
        seg.hold(1.3)
        seg.end_here()

    return [
        ("S01_title_arch", s01_title_arch),
        ("S02_uc1_vector_vs_graph", s02_uc1_vector_vs_graph),
        ("S03_inspector_pipeline", s03_inspector_pipeline),
        ("S04_graph_viz", s04_graph_viz),
        ("S05_uc2_victim_trace", s05_uc2_victim_trace),
        ("S06_uc3_global_and_uc4_pass", s06_uc3_global_and_uc4_pass),
        ("S07_uc5_shared_and_uc6_detectors", s07_uc5_shared_and_uc6_detectors),
        ("S08_uc7_vn_and_uc8_clean", s08_uc7_vn_and_uc8_clean),
        ("S09_eval_and_wrap", s09_eval_and_wrap),
    ]


# ---------------------------------------------------------------------------
# Hackathon Demo segments (D01 .. D05, target 90–115s, strictly <= 120s)
# ---------------------------------------------------------------------------
def make_demo_segments(
    base_url: str, arch_slide: Path, outro_slide: Path
) -> list[tuple[str, Callable[[K.Segment], None]]]:
    def d01_hook_arch(seg: K.Segment) -> None:
        seg.page.goto(arch_slide.resolve().as_uri(), wait_until="domcontentloaded")
        seg.page.wait_for_timeout(400)
        seg.trim_start()
        seg.chip("MuleTrace · Executable AML Law on Relate")
        seg.beat("d01_hook")
        seg.finish(tail=0.3)
        seg.hold(0.8)
        seg.end_here()

    def d02_contrast_uc1(seg: K.Segment) -> None:
        open_app(seg, base_url)
        select_retriever(seg.page, "vector")
        set_llm_toggle(seg.page, False)
        ask_sample(seg.page, 0)
        scroll_to(seg.page, 180)
        seg.trim_start()

        seg.chip("Plain Vector RAG · Misses Transaction Graph")
        seg.beat("d02_vec")
        seg.finish(tail=0.25)
        seg.hold(0.6)

        t = seg.now()
        scroll_to(seg.page, 0, smooth=False)
        select_retriever(seg.page, "graph")
        set_llm_toggle(seg.page, True)
        wait_idle(seg.page, 650)
        scroll_to(seg.page, 210)
        seg.fast_forward(t, to=0.6)

        seg.chip("GraphRAG · Cypher Detector + Verified Citations")
        seg.beat("d02_graph")
        seg.on_words([("stat", lambda: expand_citation(seg.page, "[S1]"))])
        seg.finish(tail=0.3)
        seg.hold(0.9)
        seg.end_here()

    def d03_inspector_and_graph(seg: K.Segment) -> None:
        open_app(seg, base_url)
        set_llm_toggle(seg.page, True)
        ask_sample(seg.page, 0)
        switch_tab(seg.page, "Retrieval inspector")
        scroll_to(seg.page, 95)
        seg.trim_start()

        seg.chip("Retrieval Inspector · 8-Step Trace & Bridge")
        seg.beat("d03_insp")
        seg.on_words(
            [
                (
                    "bridge",
                    lambda: scroll_el_to_top(
                        seg.page, '[data-testid="stGraphVizChart"]', offset=95
                    ),
                )
            ]
        )
        seg.finish(tail=0.3)
        seg.hold(0.7)

        t = seg.now()
        switch_tab(seg.page, "Graph")
        fit_relate_graph(seg.page, zoom_out_clicks=1)
        seg.fast_forward(t, to=0.6)

        seg.chip("Relate Evidence Subgraph (relate.viz)")
        seg.beat("d03_graph")
        seg.on_words([("PageRank", lambda: scroll_to(seg.page, 380))])
        seg.finish(tail=0.3)
        seg.hold(0.9)
        seg.end_here()

    def d04_v03_and_clean(seg: K.Segment) -> None:
        open_app(seg, base_url)
        set_llm_toggle(seg.page, True)
        ask_sample(seg.page, 1)  # V-03
        switch_tab(seg.page, "Graph")
        fit_relate_graph(seg.page, zoom_out_clicks=1)
        seg.trim_start()

        seg.chip("Victim V-03 · Scatter-Gather Diamond")
        seg.beat("d04_v03")
        seg.finish(tail=0.25)
        seg.hold(0.6)

        t = seg.now()
        switch_tab(seg.page, "Chat")
        set_llm_toggle(seg.page, False)
        ask_typed(
            seg.page,
            "Does account ACC-CLEAN-01 show signs of money laundering, and under which rule?",
        )
        switch_tab(seg.page, "Retrieval inspector")
        scroll_to(seg.page, 95)
        seg.fast_forward(t, to=0.6)

        seg.chip("Negative Control ACC-CLEAN-01 · Zero False Alarms")
        seg.beat("d04_clean")
        seg.finish(tail=0.3)
        seg.hold(0.9)
        seg.end_here()

    def d05_eval_outro(seg: K.Segment) -> None:
        open_app(seg, base_url)
        switch_tab(seg.page, "Eval")
        scroll_to(seg.page, 95)
        seg.trim_start()

        seg.chip("Eval · 96.9% vs 64.1% (+32.8pp) · 25 Gold Qs")
        seg.beat("d05_eval")
        seg.on_words(
            [
                ("hybrid", lambda: scroll_to(seg.page, 310)),
                (
                    "offline",
                    lambda: seg.page.goto(
                        outro_slide.resolve().as_uri(), wait_until="domcontentloaded"
                    ),
                ),
            ]
        )
        seg.finish(tail=0.35)
        seg.hold(1.1)
        seg.end_here()

    return [
        ("D01_hook_arch", d01_hook_arch),
        ("D02_contrast_uc1", d02_contrast_uc1),
        ("D03_inspector_and_graph", d03_inspector_and_graph),
        ("D04_v03_and_clean", d04_v03_and_clean),
        ("D05_eval_outro", d05_eval_outro),
    ]


# ---------------------------------------------------------------------------
# Synthesis, assembly, and QA helpers
# ---------------------------------------------------------------------------
def _compact_display_words(words: list[dict]) -> list[dict]:
    """Collapse multi-word spoken sequences in K.DISPLAY into single tokens so subtitles never split acronyms."""
    import re

    out = [dict(w) for w in words]
    for pattern, replacement in K.DISPLAY:
        pat_words = re.sub(r"\\b", "", pattern).split()
        n = len(pat_words)
        if n < 2:
            continue
        rx = re.compile(pattern)
        i = 0
        merged: list[dict] = []
        while i < len(out):
            if i + n <= len(out):
                span = " ".join(x["value"] for x in out[i : i + n])
                new_span, cnt = rx.subn(replacement, span)
                if cnt > 0:
                    merged.append({"time": out[i]["time"], "value": new_span})
                    i += n
                    continue
            merged.append(out[i])
            i += 1
        out = merged
    return out


def build_clips(keys: list[str] | None = None) -> dict[str, K.Clip]:
    target_keys = keys if keys is not None else list(ALL_NARRATION.keys())
    clips: dict[str, K.Clip] = {}
    for k in target_keys:
        c = K.tts(ALL_NARRATION[k], engine="edge", voice=VOICE, rate=RATE, cache=TTS_CACHE)
        shown = K._align(c.text.split(), c.words) or c.words
        compact = _compact_display_words(shown)
        c.chunks = K.phrases(compact, int(c.dur * 1000))
        clips[k] = c
    return clips


def print_tts_summary(clips: dict[str, K.Clip]) -> None:
    for label, group in (("Walkthrough", WALKTHROUGH_NARRATION), ("Demo", DEMO_NARRATION)):
        total = sum(clips[k].dur for k in group if k in clips)
        print(f"\n=== {label} TTS summary ({total:.1f}s speech across {len(group)} beats) ===")
        for k in group:
            if k in clips:
                c = clips[k]
                print(
                    f"  {k:12s} {c.dur:5.2f}s  ({len(c.words):3d} words, {len(c.chunks):2d} sub chunks)"
                )


def ffprobe_info(mp4: Path) -> dict:
    r = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_type,codec_name,width,height,sample_rate",
            "-of",
            "json",
            str(mp4),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(r.stdout)


def sample_times(total: float, n: int) -> list[float]:
    if total <= 2.0:
        return [max(0.5, total / 2)]
    step = (total - 1.6) / max(1, n - 1)
    return [round(0.8 + i * step, 2) for i in range(n)]


def assemble_and_qa(
    label: str,
    seg_names: list[str],
    out_mp4: Path,
    sheet_png: Path,
    sheet_frames: int,
    min_s: float,
    max_s: float,
) -> None:
    print(f"\n=== Assembling & checking {label}: {out_mp4.name} ===", flush=True)
    problems = K.check_overlaps(seg_names, SEG_DIR)
    if problems:
        raise RuntimeError(f"{label} overlap check failed: {problems}")

    K.assemble(seg_names, SEG_DIR, out_mp4, fps=30, fade=0.25, size=(1280, 720), loudnorm=True)

    info = ffprobe_info(out_mp4)
    dur = float(info["format"]["duration"])
    size_mb = int(info["format"]["size"]) / 1e6
    streams = [
        (s.get("codec_type"), s.get("codec_name"), s.get("width"), s.get("height"))
        for s in info["streams"]
    ]
    print(f"[ffprobe] {out_mp4.name}: {dur:.2f}s ({size_mb:.2f} MB), streams={streams}", flush=True)

    if not (min_s <= dur <= max_s):
        print(
            f"[WARN] {out_mp4.name} duration {dur:.2f}s outside target [{min_s}, {max_s}]s!",
            flush=True,
        )

    times = sample_times(dur, sheet_frames)
    K.contact_sheet(out_mp4, times, sheet_png, width=640, cols=3)
    print(f"[sheet] wrote {sheet_png} ({len(times)} frames)", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="Record & assemble MuleTrace narrated demo videos")
    ap.add_argument("--tts-only", action="store_true", help="Synthesize & cache TTS audio only")
    ap.add_argument(
        "--assemble-only", action="store_true", help="Skip recording; assemble & QA only"
    )
    ap.add_argument("--target", choices=["walkthrough", "demo", "both"], default="both")
    ap.add_argument("--only", help="Comma-separated segment names to re-record")
    args = ap.parse_args()

    DEMO_OUT.mkdir(parents=True, exist_ok=True)
    clips = build_clips()
    print_tts_summary(clips)
    if args.tts_only:
        return

    arch_wt = write_arch_slide(
        SLIDE_DIR / "arch_walkthrough.html", subtitle_badge="Full System Walkthrough · 8 Use Cases"
    )
    arch_dm = write_arch_slide(
        SLIDE_DIR / "arch_demo.html", subtitle_badge="Relate by Neo4j Hackathon Demo"
    )
    outro_wt = write_outro_slide(SLIDE_DIR / "outro_walkthrough.html", mode="walkthrough")
    outro_dm = write_outro_slide(SLIDE_DIR / "outro_demo.html", mode="demo")

    wt_names = [
        "S01_title_arch",
        "S02_uc1_vector_vs_graph",
        "S03_inspector_pipeline",
        "S04_graph_viz",
        "S05_uc2_victim_trace",
        "S06_uc3_global_and_uc4_pass",
        "S07_uc5_shared_and_uc6_detectors",
        "S08_uc7_vn_and_uc8_clean",
        "S09_eval_and_wrap",
    ]
    dm_names = [
        "D01_hook_arch",
        "D02_contrast_uc1",
        "D03_inspector_and_graph",
        "D04_v03_and_clean",
        "D05_eval_outro",
    ]

    if not args.assemble_only:
        only_set = {x.strip() for x in args.only.split(",")} if args.only else None
        with StreamlitServer() as srv:
            srv.warmup()
            to_record: list[tuple[str, Callable[[K.Segment], None]]] = []
            if args.target in ("walkthrough", "both"):
                to_record.extend(make_walkthrough_segments(srv.base_url, arch_wt, outro_wt))
            if args.target in ("demo", "both"):
                to_record.extend(make_demo_segments(srv.base_url, arch_dm, outro_dm))
            for name, fn in to_record:
                if only_set is not None and name not in only_set:
                    continue
                print(f"\n>>> Recording segment {name} ...", flush=True)
                K.record_segment(
                    name,
                    clips,
                    fn,
                    SEG_DIR,
                    viewport=(1280, 720),
                    init_scripts=(CAMERA_INIT_JS,),
                    headless=True,
                )

    if args.target in ("walkthrough", "both"):
        assemble_and_qa(
            "Walkthrough",
            wt_names,
            DEMO_OUT / "muletrace-walkthrough.mp4",
            DEMO_OUT / "sheet-walkthrough.png",
            sheet_frames=18,
            min_s=210.0,
            max_s=330.0,
        )
    if args.target in ("demo", "both"):
        assemble_and_qa(
            "Hackathon Demo",
            dm_names,
            DEMO_OUT / "muletrace-demo.mp4",
            DEMO_OUT / "sheet-demo.png",
            sheet_frames=12,
            min_s=90.0,
            max_s=115.0,
        )


if __name__ == "__main__":
    main()
