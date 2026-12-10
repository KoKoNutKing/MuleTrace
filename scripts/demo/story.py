"""Editorial timing and English narration shared by the two MuleTrace cuts."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Beat:
    shot: str
    seconds: int
    label: str
    voice: str


WALKTHROUGH = [
    Beat(
        "title",
        19,
        "S01 · One Relate file",
        "An investigator needs two kinds of evidence. What moved through the accounts, and "
        "which rule helps explain it? MuleTrace keeps knowledge, transactions, and cases in "
        "one eighteen point five three megabyte Relate file. A red flag connects the rule to "
        "a detector.",
    ),
    Beat(
        "vector",
        13,
        "S02 · UC1 · Vector baseline",
        "Start with the same account and question in both retrievers. Vector search "
        "retrieves potentially relevant text. The result has no transaction trace for this "
        "account.",
    ),
    Beat(
        "struct",
        14,
        "S02 · UC1 · GraphRAG answer",
        "Switch to graph. The structuring detector finds four near-threshold transfers, "
        "totalling thirty-eight million, seven hundred and fifty thousand Vietnamese dong. "
        "The answer cites a detector statistic and a legal passage.",
    ),
    Beat(
        "stat",
        9,
        "S02 · UC1 · Transfer evidence",
        "Open citation S one to inspect the transaction statistic behind the claim. The "
        "answer is a lead an investigator can follow.",
    ),
    Beat(
        "law",
        9,
        "S02 · UC1 · Legal evidence",
        "Citation C five opens the Article twenty-eight passage. The application checks each "
        "citation code against the current evidence pack.",
    ),
    Beat(
        "trace",
        28,
        "S03 · Eight pipeline steps",
        "Analyze identifies the intent and account. Seed retrieves candidate passages. "
        "Expand knowledge follows relationships to red flags and detectors. Detectors run "
        "bounded Cypher over the transaction graph. Reverse lookup retrieves text for fired "
        "flags. Fuse combines the evidence. Generate builds the answer. Check validates "
        "citation codes and account identifiers.",
    ),
    Beat(
        "bridge",
        13,
        "S03 · Inspect the bridge",
        "Follow a chunk to a red flag, then the detected-by edge to a detector and its "
        "account. The final check reports zero unverified sentences for this answer.",
    ),
    Beat(
        "struct_graph",
        12,
        "S04 · Relate visualization",
        "In the Graph tab, zoom to fit the local transfer neighborhood. Two sources feed the "
        "structuring account. Parallel edges show separate transfers.",
    ),
    Beat(
        "pagerank",
        9,
        "S04 · Case PageRank",
        "Below the graph, NetworkX ranks accounts within this evidence subgraph. PageRank "
        "describes connectivity in this view.",
    ),
    Beat(
        "victim",
        13,
        "S05 · UC2 · Victim V-03",
        "Ask where victim V zero three's funds went. Trace funds follows the transfers, and "
        "scatter gather detects the split across three intermediate accounts and the "
        "eventual reconvergence.",
    ),
    Beat(
        "victim_graph",
        12,
        "S05 · UC2 · Scatter and gather",
        "The Relate visualization shows the victim account, the distributor, the middle "
        "accounts and the collector. The path citations identify each route in the answer.",
    ),
    Beat(
        "global",
        11,
        "S06 · UC3 · Graph-wide search",
        "Ask what structuring is and whether it occurs anywhere in the data. The retrieved "
        "concept triggers a graph-wide detector scan without an account identifier.",
    ),
    Beat(
        "pass",
        12,
        "S06 · UC4 · Rapid pass-through",
        "The rapid pass-through example follows money arriving from a victim and leaving "
        "within minutes. Its path citations connect the movement to a money mule layering "
        "typology.",
    ),
    Beat(
        "shared",
        13,
        "S07 · UC5 · Shared infrastructure",
        "The shared-infrastructure detector links accounts through a device and an I P "
        "address. The answer cites Article nine as a starting point for reviewing customer "
        "due diligence.",
    ),
    Beat(
        "cycle",
        9,
        "S07 · UC6 · Cycle",
        "The cycle example traces a three-hop loop that returns funds to the original account.",
    ),
    Beat(
        "fanout",
        8,
        "S07 · UC6 · Fan-out",
        "Fan-out looks for one source sending funds to multiple destinations in a short window.",
    ),
    Beat(
        "fanin",
        8,
        "S07 · UC6 · Fan-in",
        "Fan-in looks for a recipient collecting transfers from multiple sending accounts.",
    ),
    Beat(
        "vietnamese",
        15,
        "S08 · UC7 · Vietnamese question",
        "The same multilingual embedding model retrieves Vietnamese evidence. The answer "
        "cites Vietnam's anti-money laundering law. The separate ten million dong biometric "
        "threshold belongs to the State Bank decision.",
    ),
    Beat(
        "clean",
        9,
        "S08 · UC8 · Negative control",
        "For the planted clean account, the template retrieves background rules and shows no "
        "transaction findings.",
    ),
    Beat(
        "clean_trace",
        8,
        "S08 · UC8 · No detector fired",
        "The inspector records an empty fired list. That is the expected result for this "
        "synthetic control.",
    ),
    Beat(
        "eval",
        15,
        "S09 · Retrieval evaluation",
        "Across twenty-five gold questions, graph retrieval reached ninety-six point nine "
        "percent context recall versus sixty-four point one for vector. That's an "
        "improvement of thirty-two point eight percentage points.",
    ),
    Beat(
        "eval_types",
        9,
        "S09 · Knowledge-only trade-off",
        "On knowledge-only questions, hybrid and graph both reach full recall. Hybrid is "
        "faster on that measured subset.",
    ),
    Beat(
        "export",
        10,
        "S09 · Export the investigation",
        "Download the Markdown investigation report directly from Chat. It records the "
        "question, answer, provider, and citations for later review.",
    ),
]


DEMO = [
    Beat(
        "title",
        14,
        "MuleTrace · Follow the evidence",
        "AML investigators need the money trail and the rule behind it. MuleTrace links them "
        "in one eighteen point five three megabyte Relate file. A red flag points to the "
        "Cypher detector that tests it.",
    ),
    Beat(
        "vector",
        9,
        "Vector baseline",
        "Vector search retrieves potentially relevant rules. It gives the investigator no "
        "transaction evidence for this account.",
    ),
    Beat(
        "struct",
        12,
        "GraphRAG · Same question",
        "Graph retrieval finds four transfers totalling thirty-eight million, seven hundred "
        "and fifty thousand dong. This answer replays a cached Amazon Bedrock response "
        "against live retrieval.",
    ),
    Beat(
        "stat",
        4,
        "S1 · Transfer statistic",
        "Open S one to inspect the transfer statistic.",
    ),
    Beat(
        "law",
        5,
        "C5 · Source passage",
        "Open C five to read the source passage.",
    ),
    Beat(
        "trace",
        12,
        "Retrieval inspector · Eight steps",
        "The inspector shows eight steps, from analyzing and seeding the query through "
        "firing detectors, retrieving supporting text, fusing evidence and checking the "
        "finished answer.",
    ),
    Beat(
        "bridge",
        8,
        "The RedFlag → Detector bridge",
        "Follow the bridge from legal chunk to red flag, through the detector, and directly "
        "to the account.",
    ),
    Beat(
        "struct_graph",
        9,
        "Relate graph · Transfer neighborhood",
        "Relate's interactive visualization gives the investigator another way to inspect "
        "the transfer neighborhood.",
    ),
    Beat(
        "victim",
        8,
        "Victim V-03 · Scatter-gather",
        "Trace victim V zero three through three branches that converge at a single collector.",
    ),
    Beat(
        "victim_graph",
        5,
        "Victim V-03 · Converging paths",
        "Each path citation identifies a route through the graph.",
    ),
    Beat(
        "clean_trace",
        6,
        "Negative control · No detector fired",
        "For the synthetic clean account, the inspector records no fired detectors.",
    ),
    Beat(
        "eval",
        10,
        "25 questions · +32.8 points context recall",
        "On twenty-five gold questions, GraphRAG reached ninety-six point nine percent "
        "context recall. Vector reached sixty-four point one.",
    ),
    Beat(
        "eval_types",
        5,
        "Knowledge only · Hybrid is faster",
        "Hybrid matched graph on knowledge recall and was faster.",
    ),
    Beat(
        "export",
        7,
        "Reproduce locally · Apache-2.0",
        "Export the report and reproduce the demo locally. MuleTrace is Apache two point oh.",
    ),
]
