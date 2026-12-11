"""Command line: `landinglint audit page.html`, `landinglint checks`."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

from . import __version__
from .llm import DEFAULT_OLLAMA_URL, explain
from .page import parse_html
from .report import render_markdown, render_text
from .rules import CATEGORY_WEIGHTS, RULES, SEVERITY_ORDER, audit


def _load(target: str, timeout: float):
    if target.startswith(("http://", "https://")):
        request = urllib.request.Request(
            target, headers={"User-Agent": f"landinglint/{__version__} "
                             "(static landing page lint)"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            html = response.read().decode(charset, errors="replace")
            return parse_html(html, source=response.geturl())
    path = Path(target)
    return parse_html(path.read_text(encoding="utf-8", errors="replace"),
                      source=str(path), base_path=path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="landinglint",
        description="Static landing page lint: conversion, metadata, "
                    "performance hints, trust/tracking and accessibility, "
                    "scored with a fix per finding.")
    parser.add_argument("--version", action="version",
                        version=f"landinglint {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("audit", help="audit local HTML files (or URLs)")
    p.add_argument("targets", nargs="+",
                   help="HTML file(s), or http(s) URL(s) to fetch once")
    p.add_argument("--format", choices=("text", "json", "markdown"),
                   default="text")
    p.add_argument("--json", action="store_true", help="shorthand for --format json")
    p.add_argument("-o", "--output", help="write the report to this file")
    p.add_argument("--min-score", type=int, metavar="N",
                   help="exit 1 if any page scores below N (CI gate)")
    p.add_argument("--fail-on", choices=("high", "medium", "low"),
                   help="exit 1 if any finding is at least this severe")
    p.add_argument("--disable", default="", metavar="RULES",
                   help="comma-separated rule ids to skip (see: landinglint checks)")
    p.add_argument("--timeout", type=float, default=15.0,
                   help="seconds to wait when fetching a URL (default 15)")
    p.add_argument("--explain", action="store_true",
                   help="optional: add an AI fix plan using YOUR OWN key "
                        "(LANDINGLINT_LLM_API_KEY) or local Ollama; "
                        "without one this is skipped, never an error")
    p.add_argument("--ollama", nargs="?", const=DEFAULT_OLLAMA_URL, default=None,
                   metavar="URL",
                   help=f"use a local Ollama for --explain (default {DEFAULT_OLLAMA_URL})")

    sub.add_parser("checks", help="list every rule, by category")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "checks":
        for category, weight in CATEGORY_WEIGHTS.items():
            print(f"\n{category} ({weight}% of the score)")
            for rule, (cat, description) in RULES.items():
                if cat == category:
                    print(f"  {rule:<28} {description}")
        return 0

    disabled = {r.strip() for r in args.disable.split(",") if r.strip()}
    unknown = disabled - set(RULES)
    if unknown:
        print(f"landinglint: unknown rule(s): {', '.join(sorted(unknown))} "
              f"(run: landinglint checks)", file=sys.stderr)
        return 2
    if args.min_score is not None and not 0 <= args.min_score <= 100:
        print("landinglint: --min-score must be 0-100", file=sys.stderr)
        return 2

    results = []
    for target in args.targets:
        try:
            page = _load(target, args.timeout)
        except (OSError, urllib.error.URLError, ValueError) as exc:
            print(f"landinglint: cannot read {target}: {exc}", file=sys.stderr)
            return 2
        results.append(audit(page, disabled=disabled))

    ai_text = ai_note = None
    if args.explain:
        ai_text, ai_note = explain(results, ollama_url=args.ollama)

    fmt = "json" if args.json else args.format
    if fmt == "json":
        payload = {"tool": "landinglint", "version": __version__,
                   "results": results}
        if args.explain:
            payload["ai_explanation"] = ai_text
            payload["ai_note"] = ai_note
        output = json.dumps(payload, indent=2) + "\n"
    else:
        output = (render_markdown(results) if fmt == "markdown"
                  else render_text(results))
        if args.explain:
            heading = "## AI fix plan (optional, your key)" if fmt == "markdown" \
                else "AI fix plan (optional, your key)\n--------------------------------"
            body = f"{ai_text}\n\n{ai_note}" if ai_text else ai_note
            output = output.rstrip() + f"\n\n{heading}\n\n{body}\n"

    if args.output:
        Path(args.output).write_text(output, encoding="utf-8")
    else:
        sys.stdout.write(output)

    if args.min_score is not None and any(r["score"] < args.min_score
                                          for r in results):
        return 1
    if args.fail_on and any(
            SEVERITY_ORDER[f["severity"]] <= SEVERITY_ORDER[args.fail_on]
            for r in results for f in r["findings"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
