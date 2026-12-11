"""Text and Markdown rendering. JSON is the audit dict itself."""

from __future__ import annotations


def _counts(result: dict) -> str:
    findings = result["findings"]
    by = {s: sum(1 for f in findings if f["severity"] == s)
          for s in ("high", "medium", "low")}
    return (f"{len(findings)} ({by['high']} high, {by['medium']} medium, "
            f"{by['low']} low)")


def render_text(results: list[dict]) -> str:
    blocks = []
    for r in results:
        s = r["stats"]
        lines = [
            "landinglint audit",
            "=================",
            f"Page: {r['source']}",
            f"Score: {r['score']}/100   Findings: {_counts(r)}",
            "  " + "   ".join(f"{c.replace('_', ' ')} {v}"
                               for c, v in r["category_scores"].items()),
            f"Words: {s['visible_words']}  CTAs: {s['ctas_found']} "
            f"({len(s['distinct_cta_labels'])} distinct)  Forms: {s['forms']} "
            f"({s['form_fields']} fields)  Images: {s['images']}  "
            f"Scripts: {s['external_scripts']}  Links: {s['links']}",
            "Tracking: " + (", ".join(s["tracking_detected"]) or "none found"),
            f"Known weight (lower bound): "
            f"{s['known_weight_bytes_lower_bound'] / 1024:.1f} KB "
            f"(HTML {s['html_bytes'] / 1024:.1f} KB + "
            f"{s['known_local_assets']} local asset(s); remote assets not downloaded)",
            "",
        ]
        if not r["findings"]:
            lines.append("No findings. That means the static HTML is clean — "
                         "it does not mean the page converts. Test the offer.")
        for i, f in enumerate(r["findings"], 1):
            lines.append(f"{i}. [{f['severity'].upper()}] {f['rule']} "
                         f"[{f['category'].replace('_', ' ')}] — {f['message']}")
            lines.append(f"   Fix: {f['fix']}")
            if f["evidence"]:
                lines.append(f"   evidence: {f['evidence']}")
            lines.append("")
        lines.append("Static HTML only: no JavaScript executed, no browser, "
                     "no real load time. Pair with Lighthouse/WebPageTest "
                     "for timings and with a real test for conversion.")
        blocks.append("\n".join(lines).rstrip())
    return "\n\n".join(blocks) + "\n"


def render_markdown(results: list[dict]) -> str:
    blocks = []
    for r in results:
        lines = [f"# landinglint — {r['source']}", "",
                 f"**Score: {r['score']}/100** · Findings: {_counts(r)}", "",
                 "| Category | Score | Weight |", "|---|---:|---:|"]
        for c, v in r["category_scores"].items():
            lines.append(f"| {c.replace('_', ' ')} | {v} | {r['category_weights'][c]}% |")
        lines += ["", "## Findings", ""]
        if not r["findings"]:
            lines.append("No findings in the static HTML.")
        for f in r["findings"]:
            lines.append(f"- **[{f['severity'].upper()}] `{f['rule']}`** — {f['message']}")
            lines.append(f"  - Fix: {f['fix']}")
            if f["evidence"]:
                lines.append(f"  - Evidence: `{f['evidence']}`")
        lines += ["", "> Static HTML analysis only: no JavaScript executed, "
                      "no browser timings. Known weight is a lower bound."]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"
