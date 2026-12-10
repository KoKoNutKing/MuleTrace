"""Command line: `uv run muletrace ask "..." [--retriever graph] [--no-llm] [--agentic]`."""

from __future__ import annotations

import argparse


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="muletrace")
    sub = parser.add_subparsers(dest="cmd", required=True)

    ask_p = sub.add_parser("ask", help="answer a question with citations")
    ask_p.add_argument("question")
    ask_p.add_argument("--retriever", choices=["vector", "hybrid", "graph"], default="graph")
    ask_p.add_argument("--no-llm", action="store_true", help="template answer, no provider")
    ask_p.add_argument("--agentic", action="store_true", help="let the agent call tools")

    args = parser.parse_args(argv)
    if args.cmd == "ask":
        from muletrace.rag.pipeline import ask

        answer = ask(
            args.question,
            retriever=args.retriever,
            use_llm=not args.no_llm,
            agentic=args.agentic,
        )
        print(answer.text)
        for c in answer.citations:
            print(f"  [{c.code}] {c.evidence_id}")


if __name__ == "__main__":
    main()
