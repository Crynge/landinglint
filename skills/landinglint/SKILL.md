---
name: landinglint
description: Audit a landing page's HTML for conversion, metadata, page-speed, tracking and accessibility problems — headline and CTA clarity, competing CTAs, form friction, title/meta/Open Graph, viewport, render-blocking scripts, image alt and dimensions, GA4/GTM/Meta pixel presence, social proof. Use when the user shares landing page HTML or a URL, asks why a page is not converting, wants a CRO or pre-launch check, or wants a CI gate on page quality. Local and free; no API key needed.
---

# landinglint

Run the local `landinglint` CLI (this repo) and brief the user from its
JSON. Do not eyeball HTML and invent findings when the tool can cite them.

## Running it

```bash
PYTHONPATH=src python3 -m landinglint audit <page.html> --format json
PYTHONPATH=src python3 -m landinglint audit https://example.com/offer --format json
PYTHONPATH=src python3 -m landinglint checks        # every rule id
# CI gate:  --min-score 80   or   --fail-on high
# opt out of a rule a team has decided against:  --disable noindex,missing_canonical
```

- Prefer the **local/build HTML** when available: it is what ships, it works
  offline, and known page weight can include referenced local assets. A URL
  is fetched once, with no JavaScript executed.
- The core needs **no API key and no account**. `--explain` is an optional
  extra that uses the user's own `LANDINGLINT_LLM_API_KEY` or a local Ollama
  (`--explain --ollama`); never ask the user for a key to run the lint, and
  never treat a skipped explanation as a failure.

## Briefing the user

- Lead with the score, the category scores, and the high-severity findings.
  Group fixes into: ship today (viewport, tracking, broken form), copy and
  offer (headline, CTA, proof), and housekeeping (metadata, alt text).
- Quote the evidence the tool gives — the actual headline, CTA labels, field
  names, script URLs — rather than paraphrasing from memory.
- A score is a way to watch the same page improve, not a conversion
  prediction. Never translate it into expected revenue or CVR lift.
- Flag the innocent explanations: `noindex` is often correct for paid-only
  pages, tracking may be injected by a consent tool or server-side, and a
  JS-rendered CTA or form is invisible to static analysis.

## Hard limits

- Static HTML only: no browser, no real load times, no above-the-fold
  layout, no Core Web Vitals. Recommend Lighthouse/WebPageTest for timings
  and a real A/B test for conversion claims.
- Do not invent social proof, ratings or customer numbers to satisfy a
  finding. Suggest where real proof would go.
- Client pages may be confidential: keep HTML local, do not paste it into
  external services, and do not commit it.
